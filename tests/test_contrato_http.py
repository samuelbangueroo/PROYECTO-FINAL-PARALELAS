"""Contrato HTTP y fallos de dependencias, sin invocar servicios externos."""

import os
from unittest.mock import Mock

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient

from app.clients.activos import InventarioNoDisponible
from app.main import crear_app
from app.repositories.telemetria import RepositorioNoDisponible
from app.schemas.telemetria import LecturaTelemetria


@pytest.fixture
def api():
    repositorio = Mock()
    repositorio.disponible.return_value = True
    repositorio.consultar.return_value = []
    aplicacion = crear_app(repositorio)
    aplicacion.state.servicio.activos = Mock()
    aplicacion.state.servicio.activos.consultar.return_value = {}
    with TestClient(aplicacion) as cliente:
        yield cliente, repositorio, aplicacion.state.servicio.activos


def datos_lectura(**cambios):
    return {
        "plantaId": "PL-001", "activoId": "A", "fechaHora": "2026-12-09T10:00:00Z",
        "metrica": "potencia", "valor": 250, "unidad": "W", **cambios,
    }


@pytest.mark.parametrize("estado", [False, RepositorioNoDisponible("sin conexión")])
def test_health_responde_503_si_la_base_falla(api, estado):
    cliente, repositorio, _ = api
    if isinstance(estado, Exception):
        repositorio.disponible.side_effect = estado
    else:
        repositorio.disponible.return_value = estado
    respuesta = cliente.get("/health")
    assert respuesta.status_code == 503
    assert respuesta.json()["baseDatos"] == "error"
    assert respuesta.json()["estado"] == "no_disponible"
    assert respuesta.json()["version"] == "1.0.0"
    assert respuesta.headers["X-Request-Id"]


def test_health_no_consulta_inventario(api):
    cliente, repositorio, inventario = api
    respuesta = cliente.get("/health")
    assert respuesta.status_code == 200
    assert respuesta.json()["baseDatos"] == "ok"
    assert respuesta.json()["version"] == "1.0.0"
    repositorio.disponible.assert_called_once()
    assert inventario.mock_calls == []


def test_fallo_inventario_responde_502_y_no_guarda(api):
    cliente, repositorio, inventario = api
    inventario.consultar.side_effect = InventarioNoDisponible("timeout")
    respuesta = cliente.post("/telemetria", json={"lecturas": [datos_lectura()]})
    assert respuesta.status_code == 502
    assert respuesta.json()["codigo"] == "DEPENDENCIA_FALLIDA"
    assert respuesta.json()["requestId"] == respuesta.headers["X-Request-Id"]
    repositorio.guardar.assert_not_called()


def test_fallo_consulta_responde_503_con_trazabilidad(api):
    cliente, repositorio, _ = api
    repositorio.consultar.side_effect = RepositorioNoDisponible("sin conexión")
    respuesta = cliente.get("/telemetria/PL-001")
    assert respuesta.status_code == 503
    assert respuesta.json()["codigo"] == "NO_DISPONIBLE"
    assert respuesta.json()["requestId"] == respuesta.headers["X-Request-Id"]


@pytest.mark.parametrize("datos", [
    {"lecturas": []},
    {"lecturas": [datos_lectura(fechaHora="2026-12-09T10:00:00")]},
    {"lecturas": [datos_lectura(valor="250")]},
    {"lecturas": [datos_lectura(estadoReportado=None)]},
    {"lecturas": [datos_lectura(campoExtra=1)]},
])
def test_entrada_invalida_no_consulta_dependencias(api, datos):
    cliente, repositorio, inventario = api
    respuesta = cliente.post("/telemetria", json=datos)
    assert respuesta.status_code == 400
    assert respuesta.json()["codigo"] == "SOLICITUD_INVALIDA"
    inventario.consultar.assert_not_called()
    repositorio.guardar.assert_not_called()


def test_consulta_propaga_filtros_y_pagina_con_una_fila_adicional(api):
    cliente, repositorio, _ = api
    repositorio.consultar.return_value = [LecturaTelemetria(**datos_lectura(valor=i)) for i in range(3)]
    respuesta = cliente.get(
        "/telemetria/PL-001?activoId=A&metrica=potencia&limit=2&offset=4"
        "&desde=2026-12-09T00:00:00Z&hasta=2026-12-10T00:00:00Z"
    )
    assert respuesta.status_code == 200
    assert [fila["valor"] for fila in respuesta.json()] == [0, 1]
    assert respuesta.headers["X-Next-Offset"] == "6"
    filtros = repositorio.consultar.call_args.args[0]
    assert (filtros.planta_id, filtros.activos_ids, filtros.metrica) == ("PL-001", ["A"], "potencia")
    assert filtros.desde.isoformat() == "2026-12-09T00:00:00+00:00"
    assert filtros.hasta.isoformat() == "2026-12-10T00:00:00+00:00"
    assert repositorio.consultar.call_args.kwargs == {"offset": 4, "limite": 3}


def test_ultima_pagina_omite_siguiente_offset(api):
    cliente, repositorio, _ = api
    repositorio.consultar.return_value = [LecturaTelemetria(**datos_lectura())]
    respuesta = cliente.get("/telemetria/PL-001?limit=2")
    assert respuesta.status_code == 200
    assert "X-Next-Offset" not in respuesta.headers


def test_rango_de_fechas_invalido_no_consulta_repositorio(api):
    cliente, repositorio, _ = api
    respuesta = cliente.get("/telemetria/PL-001?desde=2026-12-09T00:00:00Z&hasta=2026-12-09T00:00:00Z")
    assert respuesta.status_code == 400
    repositorio.consultar.assert_not_called()


def test_sobrecarga_responde_429_y_permite_health():
    repositorio = Mock()
    repositorio.disponible.return_value = True
    with TestClient(crear_app(repositorio, max_solicitudes=0)) as cliente:
        respuesta = cliente.post("/telemetria", json={"lecturas": [datos_lectura()]})
        assert respuesta.status_code == 429
        assert respuesta.headers["Retry-After"] == "1"
        assert respuesta.json()["codigo"] == "SOBRECARGA"
        assert cliente.get("/health").status_code == 200
    repositorio.guardar.assert_not_called()
