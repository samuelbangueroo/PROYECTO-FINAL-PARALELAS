"""Pruebas del cliente. El servidor simulado NO es evidencia de rendimiento."""

import contextlib
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark as bench
import graficar


@contextlib.contextmanager
def api_simulada(comportamiento="correcto"):
    peticiones = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def responder(self, body, status=200, headers=None):
            datos = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("X-Request-Id", "request-de-prueba")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(datos)

        def do_GET(self):
            if comportamiento == "redireccion":
                self.responder({}, 302, {"Location": "http://18.188.183.183:8080/health"})
            else:
                self.responder({"estado": "disponible", "baseDatos": "ok"})

        def do_POST(self):
            datos = self.rfile.read(int(self.headers["Content-Length"]))
            query = parse_qs(urlsplit(self.path).query)
            modo = query["modo"][0]
            workers = int(query["workers"][0])
            lecturas = json.loads(datos)["lecturas"]
            cantidad = len(lecturas)
            peticiones.append((modo, workers, cantidad, datos))
            reportado = "secuencial" if comportamiento == "solo_secuencial" else modo
            reales = (1 if reportado == "secuencial" else
                      min(workers, len({l["activoId"] for l in lecturas}), 4))
            descartadas = 1 if comportamiento == "descarte" else 0
            self.responder({
                "recibidas": cantidad, "procesadas": cantidad - descartadas,
                "descartadas": descartadas,
                "metricas": {
                    "modo": reportado, "workers": reales,
                    "elementos": cantidad, "duracionMs": 10 if modo == "secuencial" else 5,
                },
            })

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", peticiones
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / "medicion"

    def preparar(self):
        activos = self.folder.parent / "activos.json"
        activos.write_text(json.dumps([
            {"plantaId": "PL-001", "activoId": f"A-{i}"} for i in range(4)
        ]), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = bench.main([
                "preparar", "--salida", str(self.folder),
                "--tamanos", "4", "8", "--workers", "2", "4", "--repeticiones", "2",
                "--activos", str(activos), "--max-workers", "4",
            ])
        self.assertEqual(code, 0)
        return self.folder / "plan.json"

    def ejecutar(self, url):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return bench.main([
                "ejecutar", "--plan", str(self.folder / "plan.json"),
                "--url", url, "--confirmar-activos",
                "--nota-entorno", "PRUEBA SIMULADA, NO ES UN BENCHMARK REAL",
            ])

    def estado(self):
        return json.loads((self.folder / "estado.json").read_text(encoding="utf-8"))["estado"]

    def test_datos_reproducibles_y_sin_cambios_de_estado(self):
        activos = bench.cargar_activos(bench.EJEMPLOS)
        a = bench.crear_lote(10, activos, 2026)
        self.assertEqual(a, bench.crear_lote(10, activos, 2026))
        self.assertNotEqual(a, bench.crear_lote(10, activos, 2027))
        self.assertTrue(all("estadoReportado" not in l for l in a["lecturas"]))
        self.preparar()
        self.assertEqual(self.estado(), "PREPARADO_SIN_MEDIR")
        self.assertFalse((self.folder / "resumen.csv").exists())

    def test_rechaza_ec2_y_urls_ambiguas(self):
        for url in (
            "http://18.188.183.183:8080", "http://example.com",
            "http://localhost@18.188.183.183", "http://localhost:8080?host=otro",
            "http://localhost:8080/docs", "file:///tmp/api",
        ):
            with self.subTest(url=url), self.assertRaises(bench.BenchmarkPendiente):
                bench.validar_url_local(url)
        for url in ("http://localhost:8080", "http://127.0.0.1:8080", "http://[::1]:8080"):
            self.assertEqual(bench.validar_url_local(url), url)

    def test_modo_aun_secuencial_impide_resultados(self):
        self.preparar()
        with api_simulada("solo_secuencial") as (url, requests):
            self.assertEqual(self.ejecutar(url), 2)
        self.assertEqual(len(requests), 2)
        self.assertEqual(self.estado(), "PENDIENTE")
        self.assertFalse((self.folder / "resumen.csv").exists())
        informe = (self.folder / "informe.md").read_text(encoding="utf-8")
        self.assertIn("No se calculará mejora", informe)
        self.assertTrue((self.folder / "respuestas.jsonl").exists())

    def test_rechaza_lecturas_descartadas(self):
        self.preparar()
        with api_simulada("descarte") as (url, requests):
            self.assertEqual(self.ejecutar(url), 2)
        self.assertEqual(len(requests), 1)
        self.assertEqual(self.estado(), "PENDIENTE")
        self.assertFalse((self.folder / "resumen.csv").exists())

    def test_ejecucion_http_completa_excluye_calentamientos(self):
        self.preparar()
        with api_simulada() as (url, requests):
            self.assertEqual(self.ejecutar(url), 0)
        self.assertEqual(self.estado(), "COMPLETADO")
        with (self.folder / "muestras.csv").open(newline="", encoding="utf-8") as file:
            muestras = list(csv.DictReader(file))
        self.assertEqual(len(muestras), 12)  # 2 tamaños, 3 modos/workers, 2 rondas.
        self.assertEqual({m["fase"] for m in muestras}, {"medicion"})
        self.assertTrue(all("procesamiento_ms" not in m for m in muestras))
        self.assertEqual(len(requests), 21)  # 3 comprobaciones + 6 calentamientos + 12 medidas.
        for cantidad in (4, 8):
            payloads = {datos for _, _, n, datos in requests if n == cantidad}
            self.assertEqual(len(payloads), 1)
        resumen = json.loads((self.folder / "resumen.json").read_text(encoding="utf-8"))
        self.assertEqual(len(resumen), 6)
        for fila in resumen:
            self.assertEqual(fila["repeticiones"], 2)
            self.assertNotIn("procesamiento_mediana_ms", fila)
            self.assertNotIn("speedup_procesamiento", fila)
            self.assertGreater(fila["http_mediana_ms"], 0)
        informe = (self.folder / "informe.md").read_text(encoding="utf-8")
        self.assertIn("Tiempo total de la petición mediana ms", informe)
        self.assertNotIn("Procesamiento mediana", informe)
        with api_simulada() as (url, requests):
            self.assertEqual(self.ejecutar(url), 2)
            self.assertEqual(requests, [])  # No mezclar una segunda ejecución.

    def test_lote_modificado_no_llega_a_la_api(self):
        self.preparar()
        (self.folder / "datos" / "lote-4.json").write_text('{"lecturas":[]}', encoding="utf-8")
        with api_simulada() as (url, requests):
            self.assertEqual(self.ejecutar(url), 2)
            self.assertEqual(requests, [])
        self.assertEqual(self.estado(), "PREPARADO_SIN_MEDIR")

    def test_redireccion_no_permite_medir_contra_ec2(self):
        self.preparar()
        with api_simulada("redireccion") as (url, requests):
            self.assertEqual(self.ejecutar(url), 2)
            self.assertEqual(requests, [])
        self.assertEqual(self.estado(), "PENDIENTE")

    def test_metricas_invalidas_y_workers_incorrectos(self):
        correcto = {
            "recibidas": 2, "procesadas": 2, "descartadas": 0,
            "metricas": {"modo": "paralelo", "workers": 2, "elementos": 2, "duracionMs": 5},
        }
        for campo, valor in (
            ("workers", 1), ("elementos", 1),
        ):
            resultado = json.loads(json.dumps(correcto))
            resultado["metricas"][campo] = valor
            with self.subTest(campo=campo, valor=valor), self.assertRaises(bench.BenchmarkPendiente):
                bench.validar_resultado(resultado, 2, "paralelo", 2)

    def test_tiempo_total_cero_no_inventa_speedup(self):
        muestras = [{
            "fase": "medicion", "cantidad": 2, "modo_solicitado": modo,
            "workers_solicitados": workers, "http_ms": 0,
        } for modo, workers in (("secuencial", 1), ("paralelo", 2))]
        self.assertTrue(all(f["speedup_http"] is None for f in bench.resumir(muestras)))

    def test_validacion_no_depende_de_la_duracion_interna(self):
        resultado = {
            "recibidas": 2, "procesadas": 2, "descartadas": 0,
            "metricas": {"modo": "paralelo", "workers": 2, "elementos": 2},
        }
        bench.validar_resultado(resultado, 2, "paralelo", 2)

    def test_grafica_rechaza_estado_pendiente(self):
        self.preparar()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            graficar.main(["--carpeta", str(self.folder)])

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "matplotlib es opcional")
    def test_grafica_y_tabla_no_necesitan_tiempos_internos(self):
        self.folder.mkdir()
        bench.guardar_json(self.folder / "estado.json", {"estado": "COMPLETADO"})
        bench.escribir_csv(self.folder / "resumen.csv", [
            {"cantidad": n, "modo": modo, "workers": workers, "http_mediana_ms": tiempo}
            for n in (100, 1000)
            for modo, workers, tiempo in (("secuencial", 1, 200), ("paralelo", 2, 150))
        ])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(graficar.main(["--carpeta", str(self.folder)]), 0)
        for nombre in ("comparacion.png", "tabla-tiempo-total.png"):
            self.assertTrue((self.folder / nombre).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_no_sobrescribe_preparacion(self):
        self.preparar()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(bench.main(["preparar", "--salida", str(self.folder)]), 2)

    def test_lotes_demasiado_pequenos_para_workers(self):
        with contextlib.redirect_stderr(io.StringIO()):
            code = bench.main([
                "preparar", "--salida", str(self.folder), "--tamanos", "2", "--workers", "4",
            ])
        self.assertEqual(code, 2)
        self.assertFalse(self.folder.exists())

    def test_lotes_no_pueden_salir_del_plan(self):
        self.preparar()
        plan = json.loads((self.folder / "plan.json").read_text(encoding="utf-8"))
        plan["lotes"][0]["archivo"] = "../fuera.json"
        with self.assertRaises(bench.BenchmarkPendiente):
            bench.leer_lotes(self.folder, plan)

    def test_json_no_finito_se_rechaza(self):
        for texto in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(texto=texto), self.assertRaises(ValueError):
                json.loads(texto, parse_constant=bench.rechazar_numero_json,
                           parse_float=bench.numero_json_finito)

    def importar(self, lecturas, *opciones):
        origen = self.folder.parent / "exportacion.json"
        origen.write_text(json.dumps({"lecturas": lecturas}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return bench.main([
                "preparar", "--salida", str(self.folder), "--lecturas", str(origen),
                "--tamanos", str(len(lecturas)), *opciones,
            ])

    def test_importa_registros_sin_generarlos_y_registra_procedencia(self):
        lecturas = bench.crear_lote(8, bench.cargar_activos(bench.EJEMPLOS), 2026)["lecturas"]
        self.assertEqual(self.importar(lecturas), 0)
        plan = json.loads((self.folder / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["workers"], [2])
        self.assertEqual(plan["fuente"]["tipo"], "archivo")
        origen = self.folder.parent / "exportacion.json"
        self.assertEqual(plan["fuente"]["sha256"], bench.hashlib.sha256(origen.read_bytes()).hexdigest())
        lote = json.loads(bench.leer_lotes(self.folder, plan)[8])
        self.assertEqual(lote["lecturas"], lecturas)
        self.assertEqual(plan["lotes"][0]["activos_distintos"], 2)

    def test_importacion_no_repite_datos_para_completar_tamano(self):
        lecturas = bench.crear_lote(4, bench.cargar_activos(bench.EJEMPLOS), 2026)["lecturas"]
        self.assertEqual(self.importar(lecturas, "--tamanos", "8"), 2)
        self.assertFalse(self.folder.exists())

    def test_rechaza_pocos_activos_aunque_haya_muchas_lecturas(self):
        lecturas = bench.crear_lote(100, [bench.cargar_activos(bench.EJEMPLOS)[0]], 2026)["lecturas"]
        self.assertEqual(self.importar(lecturas), 2)
        self.assertFalse(self.folder.exists())

    def test_importacion_rechaza_estados_para_evitar_actualizar_inventario(self):
        lecturas = bench.crear_lote(4, bench.cargar_activos(bench.EJEMPLOS), 2026)["lecturas"]
        lecturas[0]["estadoReportado"] = "en_mantenimiento"
        self.assertEqual(self.importar(lecturas), 2)
        self.assertFalse(self.folder.exists())

    def test_workers_superiores_al_tope_se_rechazan_antes_de_preparar(self):
        lecturas = bench.crear_lote(8, bench.cargar_activos(bench.EJEMPLOS), 2026)["lecturas"]
        self.assertEqual(self.importar(lecturas, "--workers", "4"), 2)
        self.assertFalse(self.folder.exists())

    def test_comprobacion_usa_activos_distintos_en_exportacion_agrupada(self):
        lecturas = bench.crear_lote(8, bench.cargar_activos(bench.EJEMPLOS), 2026)["lecturas"]
        lecturas.sort(key=lambda l: l["activoId"])
        self.assertEqual(self.importar(lecturas, "--repeticiones", "1"), 0)
        with api_simulada() as (url, requests):
            self.assertEqual(self.ejecutar(url), 0)
        prueba = json.loads(requests[0][3])["lecturas"]
        self.assertEqual(len({l["activoId"] for l in prueba}), 2)

    def test_valida_activos_en_cada_prefijo_importado(self):
        lecturas = bench.crear_lote(8, bench.cargar_activos(bench.EJEMPLOS), 2026)["lecturas"]
        lecturas.sort(key=lambda l: l["activoId"])
        self.assertEqual(self.importar(lecturas, "--tamanos", "4", "8"), 2)
        self.assertFalse(self.folder.exists())


if __name__ == "__main__":
    unittest.main()
