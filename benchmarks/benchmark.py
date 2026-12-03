"""Benchmark HTTP local de Telemetría. Solo usa la biblioteca estándar."""

import argparse
import csv
import ctypes
import hashlib
from http.client import HTTPException
import ipaddress
import json
import math
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
EJEMPLOS = ROOT / "activos.ejemplo.json"


class BenchmarkPendiente(Exception):
    """Falta una condición necesaria para comparar las implementaciones."""


class SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def guardar_json(path, contenido):
    path.write_text(
        json.dumps(contenido, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def entero_positivo(texto):
    numero = int(texto)
    if numero < 1:
        raise argparse.ArgumentTypeError("Debe ser mayor o igual que 1.")
    return numero


def validar_url_local(url):
    partes = urlsplit(url)
    host = partes.hostname or ""
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host.lower() == "localhost"
    if (
        partes.scheme not in {"http", "https"} or not local
        or partes.username or partes.password or partes.query or partes.fragment
        or partes.path not in {"", "/"}
    ):
        raise BenchmarkPendiente(
            "Usa la API LOCAL: http://127.0.0.1:8080. El benchmark no se ejecuta contra EC2."
        )
    return url.rstrip("/")


def ram_total_bytes():
    if os.name == "nt":
        class EstadoMemoria(ctypes.Structure):
            _fields_ = [
                ("longitud", ctypes.c_ulong), ("carga", ctypes.c_ulong),
                ("ram", ctypes.c_ulonglong), ("ram_libre", ctypes.c_ulonglong),
                ("pagefile", ctypes.c_ulonglong), ("pagefile_libre", ctypes.c_ulonglong),
                ("virtual", ctypes.c_ulonglong), ("virtual_libre", ctypes.c_ulonglong),
                ("extendida_libre", ctypes.c_ulonglong),
            ]
        estado = EstadoMemoria()
        estado.longitud = ctypes.sizeof(estado)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(estado)):
            return estado.ram
    else:
        try:
            return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        except (ValueError, OSError, AttributeError):
            pass
    return None


def version_codigo():
    try:
        resultado = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT.parent,
            capture_output=True, text=True, timeout=5, check=True,
        )
        return resultado.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "No detectada: completar el commit de la API en --nota-entorno."


def entorno(args):
    return {
        "fecha_utc": datetime.now(timezone.utc).isoformat(),
        "sistema_operativo": platform.platform(),
        "procesador": platform.processor() or "No detectado: completar en el informe.",
        "arquitectura": platform.machine(),
        "hilos_logicos_host": os.cpu_count(),
        "nucleos_fisicos_declarados": args.nucleos_fisicos,
        "ram_total_bytes": ram_total_bytes(),
        "python": platform.python_version(),
        "commit_checkout_benchmark": version_codigo(),
        "nota_entorno_api": args.nota_entorno,
    }


def crear_lote(cantidad, activos, semilla):
    rng = random.Random(semilla)
    inicio = datetime(2026, 11, 19, tzinfo=timezone.utc)
    lecturas = []
    for indice in range(cantidad):
        activo = activos[indice % len(activos)]
        lecturas.append({
            "plantaId": activo["plantaId"], "activoId": activo["activoId"],
            "fechaHora": (inicio + timedelta(seconds=indice)).isoformat().replace("+00:00", "Z"),
            "metrica": "potencia", "valor": round(rng.uniform(50, 1000), 3), "unidad": "W",
        })
    # Omitir estadoReportado evita modificar estados de Inventario al medir.
    return {"lecturas": lecturas}


def cargar_activos(path):
    activos = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(activos, list) or not activos:
        raise BenchmarkPendiente("El archivo de activos necesita una lista no vacía.")
    for activo in activos:
        if not isinstance(activo, dict) or any(
            not isinstance(activo.get(campo), str) or not activo[campo]
            for campo in ("plantaId", "activoId")
        ):
            raise BenchmarkPendiente("Cada activo necesita plantaId y activoId válidos.")
    return activos


def bytes_lote(lote):
    return json.dumps(
        lote, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def cargar_lecturas(path):
    contenido = path.read_bytes()
    lote = json.loads(
        contenido.decode("utf-8-sig"),
        parse_constant=rechazar_numero_json, parse_float=numero_json_finito,
    )
    if not isinstance(lote, dict) or set(lote) != {"lecturas"}:
        raise BenchmarkPendiente('El archivo debe ser un lote JSON con la clave "lecturas".')
    lecturas = lote["lecturas"]
    if not isinstance(lecturas, list) or not lecturas:
        raise BenchmarkPendiente("El archivo necesita una lista no vacía de lecturas.")
    campos_requeridos = {"plantaId", "activoId", "fechaHora", "metrica", "valor", "unidad"}
    for lectura in lecturas:
        if not isinstance(lectura, dict) or set(lectura) != campos_requeridos:
            raise BenchmarkPendiente(
                "Cada lectura debe incluir plantaId, activoId, fechaHora, metrica, valor y unidad, "
                "sin estadoReportado. Exporta una carga de ingesta sin cambios de estado."
            )
        if any(not isinstance(lectura[c], str) or not lectura[c]
               for c in campos_requeridos - {"valor"}):
            raise BenchmarkPendiente("Los campos de texto de las lecturas deben ser no vacíos.")
        if type(lectura["valor"]) not in (int, float) or not math.isfinite(lectura["valor"]):
            raise BenchmarkPendiente("valor debe ser un número JSON finito.")
    return lecturas, hashlib.sha256(contenido).hexdigest()


def validar_activos_por_lote(lecturas, workers):
    cantidad = len({lectura["activoId"] for lectura in lecturas})
    if cantidad < max(workers):
        raise BenchmarkPendiente(
            f"El lote tiene {cantidad} activos distintos y se pidieron {max(workers)} workers. "
            "El paralelo reparte por activo, no por número de lecturas."
        )
    return cantidad


def lecturas_comprobacion(lecturas, cantidad):
    por_activo = {}
    for lectura in lecturas:
        por_activo.setdefault(lectura["activoId"], lectura)
        if len(por_activo) == cantidad:
            return list(por_activo.values())
    raise BenchmarkPendiente("No hay suficientes activos distintos para comprobar los workers.")


def preparar(args):
    if any(worker > 64 for worker in args.workers):
        raise BenchmarkPendiente("El contrato permite como máximo 64 workers.")
    if not 1 <= args.max_workers <= 64 or max(args.workers) > args.max_workers:
        raise BenchmarkPendiente(
            "Los workers pedidos superan --max-workers (tope MAX_WORKERS configurado en la API)."
        )
    if min(args.tamanos) < max(args.workers):
        raise BenchmarkPendiente(
            "Cada lote debe tener al menos tantas lecturas como el máximo de workers."
        )
    salida = args.salida or ROOT / "resultados" / (
        datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8]
    )
    if salida.exists():
        raise BenchmarkPendiente("La carpeta ya existe. Usa otra para conservar evidencias.")
    if args.lecturas:
        lecturas, sha256 = cargar_lecturas(args.lecturas)
        if max(args.tamanos) > len(lecturas):
            raise BenchmarkPendiente(
                f"El archivo tiene {len(lecturas)} lecturas. No se repiten ni se inventan "
                "registros para alcanzar los tamaños pedidos. Ajusta --tamanos."
            )
        activos = list({
            (l["plantaId"], l["activoId"]): {"plantaId": l["plantaId"], "activoId": l["activoId"]}
            for l in lecturas[:max(args.tamanos)]
        }.values())
        fuente = {"tipo": "archivo", "archivo": args.lecturas.name, "sha256": sha256,
                  "lecturas_disponibles": len(lecturas)}
    else:
        activos = cargar_activos(args.activos)
        fuente = {"tipo": "sintetica", "archivo": args.activos.name}
    preparados = []
    for cantidad in sorted(set(args.tamanos)):
        lote = ({"lecturas": lecturas[:cantidad]} if args.lecturas
                else crear_lote(cantidad, activos, args.semilla))
        distintos = validar_activos_por_lote(lote["lecturas"], args.workers)
        preparados.append((cantidad, bytes_lote(lote), distintos))
    (salida / "datos").mkdir(parents=True)
    lotes = []
    for cantidad, contenido, distintos in preparados:
        nombre = f"datos/lote-{cantidad}.json"
        (salida / nombre).write_bytes(contenido)
        lotes.append({
            "cantidad": cantidad, "archivo": nombre,
            "sha256": hashlib.sha256(contenido).hexdigest(),
            "activos_distintos": distintos,
        })
    plan = {
        "version": 2, "fuente": fuente, "max_workers_api_declarado": args.max_workers,
        "semilla": args.semilla, "repeticiones": args.repeticiones,
        "calentamientos": args.calentamientos, "workers": sorted(set(args.workers)),
        "activos": activos, "activos_son_ejemplos": (
            not args.lecturas and args.activos.resolve() == EJEMPLOS.resolve()
        ),
        "lotes": lotes,
    }
    guardar_json(salida / "plan.json", plan)
    guardar_json(salida / "entorno.json", entorno(args))
    guardar_json(salida / "estado.json", {"estado": "PREPARADO_SIN_MEDIR"})
    escribir_informe(salida, plan, [], "PREPARADO_SIN_MEDIR", "Todavía no hay mediciones de rendimiento.")
    print(f"Preparado: {salida}")
    print(f'Luego: python benchmarks/benchmark.py ejecutar --plan "{salida / "plan.json"}" --confirmar-activos')
    return salida


class ClienteLocal:
    def __init__(self, url, timeout):
        self.url = validar_url_local(url)
        self.timeout = timeout
        self.http = build_opener(ProxyHandler({}), SinRedirecciones())

    def solicitar(self, ruta, datos=None):
        request = Request(self.url + ruta, data=datos, headers={
            "Accept": "application/json", "Content-Type": "application/json",
            "X-Equipo-Consumidor": "equipo-2",
        })
        inicio = perf_counter()
        try:
            with self.http.open(request, timeout=self.timeout) as respuesta:
                cuerpo = respuesta.read()
                duracion = (perf_counter() - inicio) * 1000
                request_id = respuesta.headers.get("X-Request-Id")
        except HTTPError as error:
            detalle = error.read().decode("utf-8", errors="replace")[:1500]
            raise BenchmarkPendiente(
                f"HTTP {error.code} en {ruta}: {detalle}. No se reintenta el POST."
            ) from error
        except (URLError, TimeoutError, OSError, HTTPException) as error:
            raise BenchmarkPendiente(
                f"No se completó {ruta}: {error}. Comprueba la API y PostgreSQL locales. "
                "No se reintenta: el POST podría haberse guardado."
            ) from error
        try:
            contenido = json.loads(
                cuerpo, parse_constant=rechazar_numero_json, parse_float=numero_json_finito,
            )
        except (ValueError, UnicodeError) as error:
            raise BenchmarkPendiente("La API no devolvió JSON válido.") from error
        return contenido, duracion, request_id


def rechazar_numero_json(valor):
    raise ValueError(f"Número JSON no finito: {valor}")


def numero_json_finito(valor):
    numero = float(valor)
    if not math.isfinite(numero):
        rechazar_numero_json(valor)
    return numero


def validar_resultado(resultado, cantidad, modo, workers):
    if not isinstance(resultado, dict):
        raise BenchmarkPendiente("La respuesta del lote debe ser un objeto JSON.")
    for campo, esperado in (("recibidas", cantidad), ("procesadas", cantidad), ("descartadas", 0)):
        if type(resultado.get(campo)) is not int or resultado[campo] != esperado:
            raise BenchmarkPendiente(
                f"{campo}: se esperaba {esperado} y llegó {resultado.get(campo)!r}. "
                "Usa activos existentes y el mismo trabajo útil en ambos modos."
            )
    metricas = resultado.get("metricas")
    if not isinstance(metricas, dict):
        raise BenchmarkPendiente("Falta el objeto metricas.")
    if (
        metricas.get("modo") != modo or type(metricas.get("workers")) is not int
        or metricas["workers"] != workers
    ):
        raise BenchmarkPendiente(
            f"Se pidió {modo}/{workers} workers, pero la API reportó "
            f"{metricas.get('modo')!r}/{metricas.get('workers')!r}. "
            "El modo todavía no se ejecuta o no respeta workers. No se calculará mejora."
        )
    if type(metricas.get("elementos")) is not int or metricas["elementos"] != cantidad:
        raise BenchmarkPendiente("metricas.elementos no coincide con el lote.")
    duracion = metricas.get("duracionMs")
    if type(duracion) not in (float, int) or not math.isfinite(duracion) or duracion < 0:
        raise BenchmarkPendiente("metricas.duracionMs debe ser finito y no negativo.")
    return float(duracion)


def leer_lotes(carpeta, plan):
    lotes = {}
    for lote in plan["lotes"]:
        archivo = (carpeta / lote["archivo"]).resolve()
        if not archivo.is_relative_to(carpeta.resolve()):
            raise BenchmarkPendiente("Los lotes deben estar dentro de la carpeta del plan.")
        contenido = archivo.read_bytes()
        if hashlib.sha256(contenido).hexdigest() != lote["sha256"]:
            raise BenchmarkPendiente(f"El lote {lote['archivo']} cambió después de preparar el plan.")
        if len(json.loads(contenido)["lecturas"]) != lote["cantidad"]:
            raise BenchmarkPendiente("El tamaño del lote no coincide con el plan.")
        lotes[lote["cantidad"]] = contenido
    return lotes


def medir(cliente, datos, cantidad, modo, workers, fase, repeticion, carpeta):
    resultado, tiempo_http, request_id = cliente.solicitar(
        "/telemetria?" + urlencode({"modo": modo, "workers": workers}), datos,
    )
    muestra = {
        "fase": fase, "repeticion": repeticion, "cantidad": cantidad,
        "modo_solicitado": modo, "workers_solicitados": workers,
        "http_ms": tiempo_http, "request_id": request_id, "respuesta": resultado,
    }
    # Conservar también la respuesta que descubre un paralelo no implementado.
    with (carpeta / "respuestas.jsonl").open("a", encoding="utf-8") as archivo:
        archivo.write(json.dumps(muestra, ensure_ascii=False, allow_nan=False) + "\n")
    muestra["procesamiento_ms"] = validar_resultado(resultado, cantidad, modo, workers)
    return muestra


def resumir(muestras):
    grupos = {}
    for muestra in muestras:
        if muestra["fase"] == "medicion":
            clave = (muestra["cantidad"], muestra["modo_solicitado"], muestra["workers_solicitados"])
            grupos.setdefault(clave, []).append(muestra)
    filas = []
    for (cantidad, modo, workers), grupo in sorted(grupos.items()):
        tiempos = sorted(m["http_ms"] for m in grupo)
        filas.append({
            "cantidad": cantidad, "modo": modo, "workers": workers, "repeticiones": len(grupo),
            "http_mediana_ms": statistics.median(tiempos),
            "http_promedio_ms": statistics.mean(tiempos),
            "http_desviacion_ms": statistics.stdev(tiempos) if len(tiempos) > 1 else 0,
            "http_p95_ms": tiempos[math.ceil(0.95 * len(tiempos)) - 1],
            "procesamiento_mediana_ms": statistics.median(m["procesamiento_ms"] for m in grupo),
        })
    bases = {f["cantidad"]: f for f in filas if f["modo"] == "secuencial"}
    for fila in filas:
        base = bases[fila["cantidad"]]
        fila["speedup_http"] = (
            base["http_mediana_ms"] / fila["http_mediana_ms"] if fila["http_mediana_ms"] > 0 else None
        )
        fila["speedup_procesamiento"] = (
            base["procesamiento_mediana_ms"] / fila["procesamiento_mediana_ms"]
            if base["procesamiento_mediana_ms"] > 0 and fila["procesamiento_mediana_ms"] > 0 else None
        )
    return filas


def escribir_csv(path, filas):
    if filas:
        with path.open("w", newline="", encoding="utf-8") as archivo:
            writer = csv.DictWriter(archivo, fieldnames=list(filas[0]))
            writer.writeheader()
            writer.writerows(filas)


def numero_o_nd(valor):
    return f"{valor:.3f}" if valor is not None else "N/D"


def escribir_informe(carpeta, plan, filas, estado, detalle):
    equipo = json.loads((carpeta / "entorno.json").read_text(encoding="utf-8"))
    ram = equipo["ram_total_bytes"]
    lines = [
        "# Benchmark local de Telemetría", "", f"**Estado: {estado}**", "", detalle, "",
        "## Equipo y ejecución", "",
        f"- Sistema: {equipo['sistema_operativo']}",
        f"- Procesador: {equipo['procesador']}",
        f"- Hilos lógicos del host: {equipo['hilos_logicos_host']}",
        f"- Núcleos físicos declarados: {equipo['nucleos_fisicos_declarados'] or 'por completar'}",
        f"- RAM del host: {round(ram / 1024**3, 2) if ram else 'no detectada'} GiB",
        f"- Python del cliente: {equipo['python']}",
        f"- Commit del checkout del benchmark: {equipo['commit_checkout_benchmark']}",
        f"- Entorno de la API: {equipo['nota_entorno_api'] or 'por completar (commit, Docker, CPU/RAM asignadas, Inventario)'}",
        "", "## Método", "",
        f"- Fuente de lecturas: {plan['fuente']['tipo']} ({plan['fuente']['archivo']}).",
        "- Un archivo importado conserva los registros; su procedencia real debe documentarse.",
        f"- Tope MAX_WORKERS declarado para la API: {plan['max_workers_api_declarado']}.",
        f"- Lotes: {', '.join(str(l['cantidad']) for l in plan['lotes'])} lecturas.",
        f"- Workers paralelos: {plan['workers']}. Semilla: {plan['semilla']}.",
        f"- {plan['calentamientos']} calentamientos por configuración y {plan['repeticiones']} rondas medidas.",
        "- Misma carga JSON y SHA-256 para todas las configuraciones de un tamaño.",
        "- Peticiones de una en una; orden de configuraciones alternado con semilla fija.",
        "- Calentamientos y comprobaciones previas excluidos de resultados.",
        "- Tiempo total de la petición: desde el envío hasta la lectura de la respuesta. No mide CPU de forma aislada.",
        "- Procesamiento: duracionMs de la API; agrupar, particionar, procesar y reunir.",
        "- duracionMs excluye Inventario, persistencia y lectura de la petición.",
        "- Partición por activo: cada lote necesita tantos activos distintos como workers pedidos.",
        "- Speedup = mediana secuencial / mediana paralela. Mayor que 1 indica menor tiempo.",
        "- Se comprueban conteos iguales, cero descartes y modo/workers reportados.",
        "", "## Resultados", "",
    ]
    if filas:
        lines += [
            "| Lecturas | Modo | Workers | n | Petición completa mediana ms | Procesamiento mediana ms | Speedup petición completa | Speedup procesamiento |",
            "|---:|---|---:|---:|---:|---:|---:|---:|",
        ]
        for f in filas:
            lines.append(
                f"| {f['cantidad']} | {f['modo']} | {f['workers']} | {f['repeticiones']} | "
                f"{f['http_mediana_ms']:.3f} | {f['procesamiento_mediana_ms']:.3f} | "
                f"{numero_o_nd(f['speedup_http'])} | {numero_o_nd(f['speedup_procesamiento'])} |"
            )
    else:
        lines.append("No hay una comparación completa válida. No presentar tiempos de pruebas simuladas.")
    lines += [
        "", "## Interpretación y límites", "",
        "- Completar con los resultados obtenidos y la estrategia implementada por la persona 2.",
        "- Declarar paralelo no prueba que se implemente: contrastar con el código y sus pruebas.",
        "- Igualdad de conteos no demuestra igualdad del contenido persistido ni de los efectos.",
        "- Se insertan lecturas, incluidas comprobaciones y calentamientos. No se limpia la base.",
        "- Registrar el estado inicial y restaurarlo antes de repetir una ejecución completa.",
        "- Entre repeticiones se acumulan filas; el orden alternado reduce pero no elimina ese sesgo.",
        "- Usar el mismo Inventario en ambos modos. Declarar si es real o simulado y dónde se ejecuta.",
        "- Sin estadoReportado: se mide ingesta válida, no actualizaciones de estado.",
        "- Una duración de procesamiento de 0 ms impide calcular su speedup por falta de resolución.",
        "- Adjuntar evidencia de memoria, commit de la API, configuración y procedimiento de restauración.",
        "",
    ]
    (carpeta / "informe.md").write_text("\n".join(lines), encoding="utf-8")


def ejecutar(args):
    carpeta = args.plan.resolve().parent
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    if plan.get("version") != 2:
        raise BenchmarkPendiente("Prepara un plan nuevo para la API con procesamiento paralelo (versión 2).")
    if not args.confirmar_activos:
        raise BenchmarkPendiente("Confirma los IDs con Inventario y después usa --confirmar-activos.")
    estado = json.loads((carpeta / "estado.json").read_text(encoding="utf-8"))["estado"]
    if estado != "PREPARADO_SIN_MEDIR":
        raise BenchmarkPendiente("El plan ya se ejecutó. Prepara otra carpeta para no mezclar evidencias.")
    lotes = leer_lotes(carpeta, plan)
    for contenido in lotes.values():
        validar_activos_por_lote(json.loads(contenido)["lecturas"], plan["workers"])
    cliente = ClienteLocal(args.url, args.timeout)
    equipo = entorno(args)
    equipo["url_api_local"] = cliente.url
    guardar_json(carpeta / "entorno.json", equipo)
    guardar_json(carpeta / "estado.json", {"estado": "EN_EJECUCION"})
    configuraciones = [("secuencial", 1)] + [("paralelo", w) for w in plan["workers"]]
    muestras = []
    try:
        salud, _, _ = cliente.solicitar("/health")
        guardar_json(carpeta / "salud.json", salud)
        if not isinstance(salud, dict) or salud.get("estado") != "disponible" or salud.get("baseDatos") != "ok":
            raise BenchmarkPendiente("La API o la base local no están disponibles.")
        prueba = bytes_lote({
            "lecturas": lecturas_comprobacion(
                json.loads(next(iter(lotes.values())))["lecturas"], max(plan["workers"]),
            ),
        })
        cantidad_prueba = len(json.loads(prueba)["lecturas"])
        for modo, workers in configuraciones:
            medir(cliente, prueba, cantidad_prueba, modo, workers, "comprobacion", 0, carpeta)
        rng = random.Random(plan["semilla"])
        for cantidad, datos in lotes.items():
            for fase, repeticiones in (
                ("calentamiento", plan["calentamientos"]), ("medicion", plan["repeticiones"]),
            ):
                for repeticion in range(1, repeticiones + 1):
                    orden = configuraciones.copy()
                    rng.shuffle(orden)
                    for modo, workers in orden:
                        print(f"{fase}: {cantidad} lecturas, {modo}/{workers}, ronda={repeticion}", flush=True)
                        muestras.append(medir(
                            cliente, datos, cantidad, modo, workers, fase, repeticion, carpeta,
                        ))
        filas = resumir(muestras)
        escribir_csv(carpeta / "muestras.csv", [
            {k: v for k, v in m.items() if k != "respuesta"}
            for m in muestras if m["fase"] == "medicion"
        ])
        escribir_csv(carpeta / "resumen.csv", filas)
        guardar_json(carpeta / "resumen.json", filas)
        guardar_json(carpeta / "estado.json", {"estado": "COMPLETADO"})
        escribir_informe(carpeta, plan, filas, "COMPLETADO", "Comparación HTTP completada con respuestas validadas.")
        print(f"Resultados e informe: {carpeta}")
        return 0
    except (BenchmarkPendiente, KeyboardInterrupt) as error:
        detalle = str(error) or "Ejecución interrumpida."
        guardar_json(carpeta / "estado.json", {"estado": "PENDIENTE", "motivo": detalle})
        escribir_informe(carpeta, plan, [], "PENDIENTE", detalle)
        print(f"PENDIENTE: {detalle}\nEvidencia parcial: {carpeta}", file=sys.stderr)
        return 2


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    comandos = cli.add_subparsers(dest="comando", required=True)
    prep = comandos.add_parser("preparar", help="Crear datos e informe pendiente sin llamar a ninguna API.")
    fuente = prep.add_mutually_exclusive_group()
    fuente.add_argument("--activos", type=Path, default=EJEMPLOS)
    fuente.add_argument("--lecturas", type=Path, help="Importar un lote JSON sin generar lecturas.")
    prep.add_argument("--tamanos", type=entero_positivo, nargs="+", default=[100, 1000, 5000])
    prep.add_argument("--workers", type=entero_positivo, nargs="+", default=[2])
    prep.add_argument("--max-workers", type=entero_positivo, default=2,
                      help="Tope MAX_WORKERS configurado en la API (por defecto 2).")
    prep.add_argument("--repeticiones", type=entero_positivo, default=5)
    prep.add_argument("--calentamientos", type=entero_positivo, default=1)
    prep.add_argument("--semilla", type=int, default=2026)
    prep.add_argument("--salida", type=Path)
    run = comandos.add_parser("ejecutar", help="Medir exclusivamente contra la API local.")
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--url", default="http://127.0.0.1:8080")
    run.add_argument("--timeout", type=entero_positivo, default=120)
    run.add_argument("--confirmar-activos", action="store_true")
    for comando in (prep, run):
        comando.add_argument("--nucleos-fisicos", type=entero_positivo)
        comando.add_argument("--nota-entorno", default="")
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.comando == "preparar":
            preparar(args)
            return 0
        return ejecutar(args)
    except (BenchmarkPendiente, OSError, ValueError, KeyError, TypeError) as error:
        print(f"No se pudo completar: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
