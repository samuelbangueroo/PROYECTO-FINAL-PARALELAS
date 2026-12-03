"""Avance 3: procesamiento secuencial vs. paralelo (Worker Pool)."""

import os
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.clients.activos import Activo
from app.core.database import Base
from app.main import crear_app
from app.models.telemetria import LecturaTelemetria as LecturaModel
from app.repositories.telemetria import RepositorioNoDisponible, RepositorioPostgres
from app.schemas.telemetria import LoteTelemetria
from app.services.procesamiento import (
    Particionador,
    WorkerPool,
    procesar_particion,
    workers_por_defecto,
)
from app.services.telemetria import ServicioTelemetria

TOPE = 4
ESTADOS = ["operativo", "en_mantenimiento", "fuera_de_servicio"]
T0 = datetime(2026, 11, 19, 10, tzinfo=UTC)


# ------------------------------------------------------------------ dobles ----


class ClienteActivosFalso:
    """Inventario en memoria: cada activo pertenece a la planta indicada."""

    def __init__(self, activos: dict[str, str]) -> None:
        self.activos = activos
        self.cambios = []

    def consultar(self, ids):
        return {
            i: Activo(id=i, plantaId=self.activos[i], estado="operativo",
                      actualizadoEn=datetime(2026, 1, 1, tzinfo=UTC))
            for i in dict.fromkeys(ids) if i in self.activos
        }

    def actualizar_estados(self, cambios):
        self.cambios.append([c.model_dump() for c in cambios])

    def ids_por_tipo(self, planta_id, tipo):
        return []


class RepositorioMemoria:
    def __init__(self, falla: bool = False) -> None:
        self.filas = []
        self.falla = falla

    def guardar(self, lecturas):
        if self.falla:
            raise RepositorioNoDisponible("falla simulada")
        self.filas.extend(l.model_dump() for l in lecturas)

    def consultar(self, filtros, *, offset, limite):
        return []

    def disponible(self):
        return True


@pytest.fixture(scope="module")
def pool():
    pool = WorkerPool(tope=TOPE)
    yield pool
    pool.cerrar()


def servicio(pool, activos, repositorio=None):
    return ServicioTelemetria(repositorio or RepositorioMemoria(), ClienteActivosFalso(activos), pool)


def lectura(activo, minuto, valor=1.0, *, planta="PL-001", estado=None):
    datos = dict(plantaId=planta, activoId=activo, fechaHora=(T0 + timedelta(minutes=minuto)).isoformat(),
                 metrica="potencia", valor=valor, unidad="W")
    if estado:
        datos["estadoReportado"] = estado
    return datos


def lote_mixto(n=2_000, activos=37, semilla=7):
    """Lecturas desordenadas, con estados, activos desconocidos y de otra planta."""
    rnd = random.Random(semilla)
    datos = []
    for _ in range(n):
        a = rnd.randrange(activos + 3)  # los 3 últimos IDs no existen en Inventario
        planta = "PL-002" if rnd.random() < 0.05 else "PL-001"
        estado = rnd.choice(ESTADOS + [None, None])
        datos.append(lectura(f"A-{a}", rnd.randrange(10_000), rnd.uniform(-50, 500),
                             planta=planta, estado=estado))
    inventario = {f"A-{a}": "PL-001" for a in range(activos)}
    return LoteTelemetria(lecturas=datos), inventario


# ------------------------------------------------------------ equivalencia ----


@pytest.mark.parametrize("workers", [1, 2, 3, 4, 8, None])
def test_secuencial_y_paralelo_son_equivalentes(pool, workers):
    lote, inventario = lote_mixto()
    s_sec, s_par = servicio(pool, inventario), servicio(pool, inventario)

    r_sec = s_sec.registrar(lote, modo="secuencial")
    r_par = s_par.registrar(lote, modo="paralelo", workers=workers)

    campos = ("recibidas", "procesadas", "descartadas", "activosInvalidos")
    assert [getattr(r_sec, c) for c in campos] == [getattr(r_par, c) for c in campos]
    assert r_sec.descartadas > 0 and r_sec.activosInvalidos
    assert s_sec.repositorio.filas == s_par.repositorio.filas  # mismas filas, mismo orden
    validas = [l for l in lote.lecturas if l.activoId in inventario and l.plantaId == "PL-001"]
    p_sec = s_sec.procesar(validas, "secuencial", None)
    p_par = s_par.procesar(validas, "paralelo", workers)
    assert p_sec.resumenes == p_par.resumenes  # mismas estadísticas y cambios de estado
    assert sum(len(r["cambios"]) for r in p_sec.resumenes) > 0


def test_colapsa_rachas_y_calcula_estadisticas():
    particion = [("A", [
        (0, T0 + timedelta(minutes=4), 4.0, "operativo"),
        (1, T0 + timedelta(minutes=2), 2.0, "en_mantenimiento"),
        (2, T0 + timedelta(minutes=1), 1.0, "en_mantenimiento"),
        (3, T0 + timedelta(minutes=3), 3.0, None),  # sin estado: no corta la racha
        (4, T0, 10.0, "operativo"),
    ])]
    [r] = procesar_particion(particion)
    assert [(c["indice"], c["estado"]) for c in r["cambios"]] == [
        (4, "operativo"), (2, "en_mantenimiento"), (0, "operativo"),
    ]
    assert (r["cantidad"], r["minimo"], r["maximo"], r["media"]) == (5, 1.0, 10.0, 4.0)


@pytest.mark.parametrize("workers", [2, 4])
def test_transporte_compacto_conserva_microsegundos_zonas_y_fechas_extremas(pool, workers):
    fechas = [
        "9999-12-31T23:59:59.999999-23:59",
        "2026-11-19T11:00:00.000002Z",
        "0001-01-01T00:00:00.000001+23:59",
        "2026-11-19T12:00:00.000001+01:00",
        "2026-11-19T11:00:00.000001Z",
    ]
    datos = [
        {**lectura(a, 0, float(i), estado=ESTADOS[i % len(ESTADOS)]), "fechaHora": fecha}
        for a in ("A", "B", "C", "D") for i, fecha in enumerate(fechas)
    ]
    lote = LoteTelemetria(lecturas=datos)
    s = servicio(pool, {})
    esperado = s.procesar(lote.lecturas, "secuencial", 1)
    obtenido = s.procesar(lote.lecturas, "paralelo", workers)
    assert obtenido.resumenes == esperado.resumenes
    assert obtenido.workers == workers
    for resumen in obtenido.resumenes:
        for cambio in resumen["cambios"]:
            original = lote.lecturas[cambio["indice"]].fechaHora
            assert cambio["fechaHora"].isoformat() == original.isoformat()


def test_pool_conserva_el_camino_original_para_fechas_sin_zona(pool):
    lecturas = [
        SimpleNamespace(activoId=a, fechaHora=datetime(2026, 1, 1, 0, minuto),
                        valor=float(minuto), estadoReportado="operativo")
        for a in ("A", "B") for minuto in (3, 1, 2)
    ]
    grupos = Particionador.agrupar(
        (l.activoId, (i, l.fechaHora, l.valor, l.estadoReportado))
        for i, l in enumerate(lecturas)
    )
    esperado = procesar_particion(grupos)
    obtenido, usados = pool.procesar_lecturas(lecturas, 2)
    assert obtenido == esperado
    assert usados == 2


def test_claves_utc_conservan_orden_extremos_precision_y_fechas_originales(pool):
    fechas = [
        "9999-12-31T23:59:59.999999Z", "0001-01-01T00:00:00.000001Z",
        "2026-11-19T10:00:00.000002Z", "2026-11-19T10:00:00.000001Z",
        "2026-11-19T10:00:00.000001Z",
    ]
    lote = LoteTelemetria(lecturas=[
        {**lectura(a, 0, float(i), estado=ESTADOS[i % 3]), "fechaHora": fecha}
        for a in ("A", "B") for i, fecha in enumerate(fechas)
    ])
    grupos = pool._agrupar_fechas_utc(lote.lecturas)
    assert grupos is not None
    assert all(isinstance(l[1], bytes) for _, ls in grupos for l in ls)
    s = servicio(pool, {})
    esperado = s.procesar(lote.lecturas, "secuencial", 1).resumenes
    obtenido = s.procesar(lote.lecturas, "paralelo", 2).resumenes
    assert obtenido == esperado
    for resumen in obtenido:
        for cambio in resumen["cambios"]:
            assert cambio["fechaHora"] is lote.lecturas[cambio["indice"]].fechaHora


def test_peticiones_paralelas_concurrentes_conservan_sus_propias_fechas(pool):
    lotes = [lote_mixto(n=500, semilla=i)[0] for i in range(4)]
    s = servicio(pool, {})
    esperados = [s.procesar(lote.lecturas, "secuencial", 1).resumenes for lote in lotes]
    with ThreadPoolExecutor(max_workers=4) as clientes:
        obtenidos = list(clientes.map(
            lambda lote: s.procesar(lote.lecturas, "paralelo", 2).resumenes, lotes
        ))
    assert obtenidos == esperados


# ------------------------------------------------------------ particionador ----


def test_particionador_no_divide_activos_ni_pierde_lecturas():
    rnd = random.Random(1)
    entrada = [(f"A-{rnd.randrange(50)}", (i, T0, 1.0, None)) for i in range(5_000)]
    grupos = Particionador.agrupar(entrada)
    for n in (1, 2, 3, 4, 8, 64):
        particiones = Particionador.repartir(grupos, n)
        assert len(particiones) == min(n, len(grupos))
        activos = [a for p in particiones for a, _ in p]
        assert len(activos) == len(set(activos))  # cada activo en una sola partición
        indices = sorted(l[0] for p in particiones for _, ls in p for l in ls)
        assert indices == list(range(5_000))  # nada se pierde ni se duplica
        for p in particiones:
            for a, ls in p:
                assert all(entrada[l[0]][0] == a for l in ls)


def test_particionador_reparte_equilibrado():
    rnd = random.Random(2)
    grupos = [(f"A-{i}", [(0, T0, 1.0, None)] * rnd.randint(1, 300)) for i in range(200)]
    for n in (2, 4, 8):
        cargas = [sum(len(ls) for _, ls in p) for p in Particionador.repartir(grupos, n)]
        # Garantía del greedy LPT: la diferencia no supera el grupo más grande.
        assert max(cargas) - min(cargas) <= max(len(ls) for _, ls in grupos)
        assert max(cargas) / (sum(cargas) / n) < 1.05


# ---------------------------------------------------------------- métricas ----


@pytest.mark.parametrize(("modo", "pedidos", "esperados"), [
    ("secuencial", None, 1),
    ("secuencial", 8, 1),
    ("paralelo", 1, 1),
    ("paralelo", 2, 2),
    ("paralelo", 8, TOPE),   # tope aplicado
    ("paralelo", 64, TOPE),
    ("paralelo", None, workers_por_defecto(TOPE)),
])
def test_metricas_reportan_lo_ejecutado(pool, modo, pedidos, esperados):
    lote, inventario = lote_mixto(n=500, activos=20)
    r = servicio(pool, inventario).registrar(lote, modo=modo, workers=pedidos)
    assert r.metricas.modo == modo
    assert r.metricas.workers == esperados
    assert r.metricas.elementos == r.procesadas == r.recibidas - r.descartadas
    assert isinstance(r.metricas.duracionMs, int) and r.metricas.duracionMs >= 0


def test_sin_lecturas_validas(pool):
    lote = LoteTelemetria(lecturas=[lectura("X", 0)])
    s = servicio(pool, {})
    r = s.registrar(lote, modo="paralelo", workers=4)
    assert (r.procesadas, r.descartadas, r.metricas.workers, r.metricas.elementos) == (0, 1, 1, 0)
    assert s.repositorio.filas == []


# ------------------------------------------------------------- casos borde ----


@pytest.mark.parametrize("modo", ["secuencial", "paralelo"])
def test_lote_de_una_lectura(pool, modo):
    s = servicio(pool, {"A": "PL-001"})
    r = s.registrar(LoteTelemetria(lecturas=[lectura("A", 0, estado="operativo")]), modo, 8)
    assert (r.procesadas, r.metricas.workers, r.metricas.elementos) == (1, 1, 1)
    assert len(s.repositorio.filas) == 1


def test_un_solo_activo_con_muchas_lecturas(pool):
    lote = LoteTelemetria(lecturas=[lectura("A", 9_999 - i, float(i)) for i in range(10_000)])
    s = servicio(pool, {"A": "PL-001"})
    r = s.registrar(lote, "paralelo", 4)
    assert (r.procesadas, r.metricas.workers) == (10_000, 1)  # un activo nunca se divide
    [resumen] = s.procesar(list(lote.lecturas), "paralelo", 4).resumenes
    assert (resumen["cantidad"], resumen["minimo"], resumen["maximo"]) == (10_000, 0.0, 9_999.0)


def test_mas_workers_que_activos(pool):
    lote = LoteTelemetria(lecturas=[lectura(a, m) for a in "ABC" for m in range(5)])
    r = servicio(pool, dict.fromkeys("ABC", "PL-001")).registrar(lote, "paralelo", 64)
    assert (r.procesadas, r.metricas.workers) == (15, 3)


# ------------------------------------------------------------- atomicidad ----


@pytest.fixture
def sesiones():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[LecturaModel.__table__])
    with engine.begin() as conn:  # falla a mitad del INSERT, tras filas ya insertadas
        conn.execute(text(
            "CREATE TRIGGER falla BEFORE INSERT ON lecturas WHEN NEW.activoId = 'FALLA' "
            "BEGIN SELECT RAISE(ABORT, 'falla simulada'); END"
        ))
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.mark.parametrize("modo", ["secuencial", "paralelo"])
def test_si_falla_el_guardado_no_queda_nada(pool, sesiones, modo):
    repositorio = RepositorioPostgres(sesiones)
    activos = {"A": "PL-001", "B": "PL-001", "FALLA": "PL-001"}
    s = servicio(pool, activos, repositorio)
    datos = [lectura(a, m) for a in ("A", "B") for m in range(50)] + [lectura("FALLA", 99)]
    with pytest.raises(RepositorioNoDisponible):
        s.registrar(LoteTelemetria(lecturas=datos), modo, 4)
    with sesiones() as db:
        assert db.scalar(select(func.count()).select_from(LecturaModel)) == 0

    s.registrar(LoteTelemetria(lecturas=datos[:-1]), modo, 4)  # sin la fila que falla
    with sesiones() as db:
        assert db.scalar(select(func.count()).select_from(LecturaModel)) == 100


# -------------------------------------------------------------- validación ----


@pytest.fixture(scope="module")
def cliente(pool):
    app = crear_app(RepositorioMemoria())
    app.state.servicio = servicio(pool, {"A": "PL-001", "B": "PL-001"})
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("query", [
    "modo=rapido", "modo=", "workers=0", "workers=65", "workers=dos",
    "modo=paralelo&workers=-1",
])
def test_parametros_invalidos_responden_400(cliente, query):
    r = cliente.post(f"/telemetria?{query}", json={"lecturas": [lectura("A", 0)]})
    assert r.status_code == 400
    cuerpo = r.json()
    assert cuerpo["codigo"] == "SOLICITUD_INVALIDA"
    assert {"mensaje", "requestId", "detalles"} <= cuerpo.keys()
    assert cuerpo["detalles"][0]["campo"] in {"modo", "workers"}


@pytest.mark.parametrize(("query", "modo", "workers"), [
    ("", "paralelo", min(workers_por_defecto(TOPE), 2)),
    ("modo=secuencial&workers=4", "secuencial", 1),
    ("modo=paralelo&workers=64", "paralelo", 2),
])
def test_endpoint_devuelve_metricas(cliente, query, modo, workers):
    datos = [lectura(a, m) for a in "AB" for m in range(3)] + [lectura("Z", 0)]
    r = cliente.post(f"/telemetria?{query}", json={"lecturas": datos})
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["procesadas"], cuerpo["descartadas"], cuerpo["activosInvalidos"]) == (6, 1, ["Z"])
    assert cuerpo["metricas"]["modo"] == modo
    assert cuerpo["metricas"]["workers"] == workers
    assert cuerpo["metricas"]["elementos"] == 6
