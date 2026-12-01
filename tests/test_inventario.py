import io
import json
import os
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.clients.activos import ClienteActivos, InventarioNoDisponible
from app.main import crear_app
from app.schemas.telemetria import LoteTelemetria
from app.services.telemetria import ConsultaLecturas, ServicioTelemetria


def activo(id_activo):
    return {
        "id": id_activo,
        "plantaId": "PL-001",
        "estado": "operativo",
        "actualizadoEn": "2026-11-19T10:00:00Z",
    }


def lectura(id_activo, *, planta="PL-001", minuto=0, estado=None):
    datos = {
        "plantaId": planta,
        "activoId": id_activo,
        "fechaHora": f"2026-11-19T11:{minuto:02}:00Z",
        "metrica": "potencia",
        "valor": 200,
        "unidad": "W",
    }
    if estado is not None:
        datos["estadoReportado"] = estado
    return datos


class IntegracionInventarioTest(unittest.TestCase):
    def setUp(self):
        self.repositorio = Mock()
        self.cliente = ClienteActivos("http://inventario.test")
        self.servicio = ServicioTelemetria(self.repositorio, self.cliente)
        self.consultas = []
        self.cambios = []
        parche = patch("app.clients.activos.urlopen", side_effect=self.responder)
        self.http = parche.start()
        self.addCleanup(parche.stop)

    def responder(self, peticion, *, timeout):
        self.assertEqual(peticion.get_header("X-equipo-consumidor"), "equipo-2")
        datos = json.loads(peticion.data)
        if peticion.full_url.endswith("/activos/consulta"):
            ids = datos["ids"]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertLessEqual(len(ids), 200)
            self.consultas.append(ids)
            respuesta = {
                "encontrados": [activo(item) for item in ids if item != "DESCONOCIDO"],
                "desconocidos": [item for item in ids if item == "DESCONOCIDO"],
            }
        else:
            self.assertTrue(peticion.full_url.endswith("/activos/actualizaciones-estado"))
            cambios = datos["cambios"]
            self.assertEqual(len(cambios), len({cambio["id"] for cambio in cambios}))
            self.assertLessEqual(len(cambios), 100)
            self.cambios.append(cambios)
            respuesta = {
                "resultados": [
                    {"id": cambio["id"], "resultado": "actualizado"} for cambio in cambios
                ]
            }
        return io.BytesIO(json.dumps(respuesta).encode())

    def test_descarta_desconocidos_y_activos_de_otra_planta(self):
        lote = LoteTelemetria(lecturas=[
            lectura("A"),
            lectura("A", planta="PL-002", estado="en_mantenimiento"),
            lectura("DESCONOCIDO", estado="fuera_de_servicio"),
        ])
        resultado = self.servicio.registrar(lote)
        self.assertEqual(self.consultas, [["A", "DESCONOCIDO"]])
        self.assertEqual((resultado.recibidas, resultado.procesadas, resultado.descartadas), (3, 1, 2))
        self.assertEqual(resultado.activosInvalidos, ["A", "DESCONOCIDO"])
        self.repositorio.guardar.assert_called_once_with([lote.lecturas[0]])
        self.assertEqual(self.cambios, [])

    def test_agrupa_ids_y_limita_solicitudes(self):
        lote = LoteTelemetria(lecturas=[
            lectura(f"A-{i}", estado="en_mantenimiento") for i in range(201)
        ])
        self.servicio.registrar(lote)
        self.assertEqual([len(ids) for ids in self.consultas], [200, 1])
        self.assertEqual([len(cambios) for cambios in self.cambios], [100, 100, 1])
        self.repositorio.guardar.assert_called_once_with(lote.lecturas)

    def test_conserva_primer_cambio_de_cada_racha(self):
        lote = LoteTelemetria(lecturas=[
            lectura("A", minuto=4, estado="operativo"),
            lectura("A", minuto=2, estado="en_mantenimiento"),
            lectura("A", minuto=1, estado="en_mantenimiento"),
            lectura("B", minuto=3, estado="fuera_de_servicio"),
            lectura("A", minuto=0, estado="operativo"),
        ])
        self.servicio.registrar(lote)
        self.assertEqual(self.cambios, [
            [
                {"id": "A", "estado": "en_mantenimiento",
                 "actualizadoEn": "2026-11-19T11:01:00Z", "origen": "telemetria"},
                {"id": "B", "estado": "fuera_de_servicio",
                 "actualizadoEn": "2026-11-19T11:03:00Z", "origen": "telemetria"},
            ],
            [{"id": "A", "estado": "operativo",
              "actualizadoEn": "2026-11-19T11:04:00Z", "origen": "telemetria"}],
        ])

    def test_fallo_inventario_no_persiste_lote(self):
        self.http.side_effect = HTTPError("", 503, "", {}, io.BytesIO())
        with self.assertRaisesRegex(InventarioNoDisponible, "respondió 503"):
            self.servicio.registrar(LoteTelemetria(lecturas=[lectura("A")]))
        self.repositorio.guardar.assert_not_called()

    def test_tipo_activo_consulta_inventario_antes_de_paginar_lecturas(self):
        respuestas = [io.BytesIO(json.dumps({"datos": [activo(id_)], "total": 2}).encode())
                      for id_ in ("A", "B")]
        self.http.side_effect = respuestas
        self.repositorio.consultar.return_value = []
        self.servicio.consultar(
            ConsultaLecturas("PL-001", None, None, "B", "panel_solar", None),
            offset=0, limite=10,
        )
        urls = [llamada.args[0].full_url for llamada in self.http.call_args_list]
        self.assertEqual(urls, [
            "http://inventario.test/activos?plantaId=PL-001&tipo=panel_solar&limit=100&offset=0",
            "http://inventario.test/activos?plantaId=PL-001&tipo=panel_solar&limit=100&offset=1",
        ])
        self.assertEqual(self.repositorio.consultar.call_args.args[0].activos_ids, ["B"])

    def test_fabrica_usa_repositorio_inyectado(self):
        self.assertIs(crear_app(self.repositorio).state.servicio.repositorio, self.repositorio)
