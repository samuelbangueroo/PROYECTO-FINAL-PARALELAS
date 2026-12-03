"""Procesamiento del lote: Dispatcher/Particionador, Worker Pool y Procesador Secuencial.

Patrón del DAS: Worker Pool con descomposición de datos. La unidad de partición
es el activo: todas las lecturas de un mismo ``activoId`` van a la misma
partición. Las dos versiones (secuencial y paralela) ejecutan la misma función
pura ``procesar_particion``; solo cambia cómo se reparten los datos.

Este módulo usa solo la biblioteca estándar a propósito: los procesos del pool
lo importan, y así no cargan SQLAlchemy, pydantic ni la configuración de la app
(menos memoria por proceso). Tampoco toca la base de datos ni la red: recibe
tuplas en memoria y devuelve diccionarios.
"""

import heapq
import multiprocessing
import os
from collections.abc import Iterable, Sequence
from concurrent.futures import Executor, ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Generic, Protocol, TypedDict, TypeVar

Fecha = TypeVar("Fecha", datetime, int, bytes)
EPOCA = datetime(1970, 1, 1, tzinfo=timezone.utc)
SIN_DESFASE = timedelta(0)

# (indice en el lote, fechaHora, valor, estadoReportado o None)
Lectura = tuple[int, Fecha, float, str | None]
# (activoId, lecturas del activo)
GrupoActivo = tuple[str, list[Lectura[Fecha]]]
Particion = list[GrupoActivo[Fecha]]


class CambioDetectado(TypedDict, Generic[Fecha]):
    indice: int  # posición de la lectura en el lote recibido
    fechaHora: Fecha
    estado: str


class ResumenActivo(TypedDict, Generic[Fecha]):
    activoId: str
    cantidad: int
    minimo: float
    maximo: float
    media: float
    cambios: list[CambioDetectado[Fecha]]


class LecturaEntrada(Protocol):
    """Campos leídos en el proceso principal, sin importar modelos de la API."""

    @property
    def activoId(self) -> str: ...

    @property
    def fechaHora(self) -> datetime: ...

    @property
    def valor(self) -> float: ...

    @property
    def estadoReportado(self) -> str | None: ...


# ---------------------------------------------------------------- Worker ----


def procesar_particion(particion: Particion[Fecha]) -> list[ResumenActivo[Fecha]]:
    """Trabajo de un worker sobre su partición. Pura: sin E/S ni estado global.

    Por cada activo:
    - ordena sus lecturas por ``fechaHora`` (empate: orden de llegada);
    - si traen ``estadoReportado``, colapsa las rachas consecutivas del mismo
      estado y conserva la primera lectura de cada racha. Las lecturas sin
      estado no cortan la racha. La primera racha también cuenta como cambio:
      aquí no se compara con el estado vigente en Inventario;
    - calcula cantidad, mínimo, máximo y media de ``valor``.
    """
    resultados: list[ResumenActivo[Fecha]] = []
    for activo_id, lecturas in particion:
        ordenadas = sorted(lecturas, key=lambda lectura: (lectura[1], lectura[0]))
        cambios: list[CambioDetectado[Fecha]] = []
        anterior: str | None = None
        total = 0.0
        minimo = maximo = ordenadas[0][2]
        for indice, fecha_hora, valor, estado in ordenadas:
            total += valor
            if valor < minimo:
                minimo = valor
            elif valor > maximo:
                maximo = valor
            if estado is not None and estado != anterior:
                cambios.append({"indice": indice, "fechaHora": fecha_hora, "estado": estado})
                anterior = estado
        resultados.append({
            "activoId": activo_id,
            "cantidad": len(ordenadas),
            "minimo": minimo,
            "maximo": maximo,
            "media": total / len(ordenadas),
            "cambios": cambios,
        })
    return resultados


# ------------------------------------------------ Dispatcher / Particionador ----


class Particionador:
    """Agrupa por activo y reparte los grupos en particiones equilibradas."""

    @staticmethod
    def agrupar(lecturas: Iterable[tuple[str, Lectura[Fecha]]]) -> list[GrupoActivo[Fecha]]:
        grupos: dict[str, list[Lectura[Fecha]]] = {}
        for activo_id, lectura in lecturas:
            grupos.setdefault(activo_id, []).append(lectura)
        return list(grupos.items())

    @staticmethod
    def repartir(grupos: Sequence[GrupoActivo[Fecha]], n: int) -> list[Particion[Fecha]]:
        """Greedy LPT: asigna los grupos de mayor a menor a la partición con menos
        lecturas. Un activo nunca se divide. Devuelve como máximo ``n`` particiones,
        sin particiones vacías (``min(n, len(grupos))``)."""
        n = max(1, min(n, len(grupos)))
        particiones: list[Particion[Fecha]] = [[] for _ in range(n)]
        carga = [(0, i) for i in range(n)]  # heap de (lecturas asignadas, partición)
        # Empate de tamaño: por activoId, para que el reparto sea determinista.
        for grupo in sorted(grupos, key=lambda g: (-len(g[1]), g[0])):
            lecturas, i = heapq.heappop(carga)
            particiones[i].append(grupo)
            heapq.heappush(carga, (lecturas + len(grupo[1]), i))
        return [p for p in particiones if p]


def reunir(resultados: Iterable[list[ResumenActivo[Fecha]]]) -> list[ResumenActivo[Fecha]]:
    """Une los resultados de las particiones en orden por activoId (determinista)."""
    return sorted((r for parte in resultados for r in parte), key=lambda r: r["activoId"])


# ---------------------------------------------------- Procesador Secuencial ----


class ProcesadorSecuencial:
    """Línea base: la misma función sobre una sola partición con todo el lote."""

    workers = 1

    def procesar(self, grupos: Sequence[GrupoActivo[datetime]]) -> list[ResumenActivo[datetime]]:
        return reunir([procesar_particion(list(grupos))])


# --------------------------------------------------------------- Worker Pool ----


def workers_por_defecto(tope: int) -> int:
    """``min(CPUs disponibles para el proceso, tope)``."""
    return max(1, min(os.process_cpu_count() or 1, tope))


class WorkerPool:
    """Pool de procesos persistente (se crea en la primera petición paralela).

    ``ProcessPoolExecutor`` porque el trabajo es de CPU y el GIL impide que los
    hilos aceleren. Se usa ``forkserver``: la API atiende peticiones en hilos y
    hacer ``fork`` de un proceso con hilos no es seguro. Los procesos se crean
    a demanda hasta ``tope`` y se reutilizan entre peticiones.
    """

    def __init__(self, tope: int) -> None:
        if tope < 1:
            raise ValueError("el tope de workers debe ser >= 1")
        self.tope = tope
        self._executor: Executor | None = None
        self._lock = Lock()

    def workers_efectivos(self, pedidos: int | None, n_grupos: int) -> int:
        """``min(workers pedidos, cantidad de activos, tope)``."""
        pedidos = workers_por_defecto(self.tope) if pedidos is None else pedidos
        return max(1, min(pedidos, n_grupos, self.tope))

    def procesar(self, particiones: Sequence[Particion[datetime]]) -> list[ResumenActivo[datetime]]:
        return self._ejecutar_particiones(particiones)

    def procesar_lecturas(
        self, lecturas: Sequence[LecturaEntrada], pedidos: int | None
    ) -> tuple[list[ResumenActivo[datetime]], int]:
        """Agrupa y envía claves exactas, no objetos datetime por lectura.

        UTC usa la representación binaria cronológica de datetime (sin fold).
        Otras zonas fijas usan microsegundos enteros, sin redondeos de float.
        Las zonas dependientes de la fecha conservan la representación original.
        Todo el estado de esta petición es local; el pool solo comparte el executor.
        """
        grupos_utc = self._agrupar_fechas_utc(lecturas)
        if grupos_utc is not None:
            return self._procesar_grupos_compactos(grupos_utc, lecturas, pedidos)
        grupos = self._agrupar_fechas_compactas(lecturas)
        if grupos is None:
            originales = Particionador.agrupar(
                (l.activoId, (i, l.fechaHora, l.valor, l.estadoReportado))
                for i, l in enumerate(lecturas)
            )
            if not originales:
                return [], 1
            particiones = Particionador.repartir(
                originales, self.workers_efectivos(pedidos, len(originales))
            )
            return self.procesar(particiones), len(particiones)
        return self._procesar_grupos_compactos(grupos, lecturas, pedidos)

    def _procesar_grupos_compactos(
        self, grupos: Sequence[GrupoActivo[Fecha]],
        lecturas: Sequence[LecturaEntrada], pedidos: int | None,
    ) -> tuple[list[ResumenActivo[datetime]], int]:
        if not grupos:
            return [], 1
        particiones_compactas = Particionador.repartir(
            grupos, self.workers_efectivos(pedidos, len(grupos))
        )
        resultados = self._ejecutar_particiones(particiones_compactas)
        return [self._restaurar_fechas(r, lecturas) for r in resultados], len(particiones_compactas)

    @staticmethod
    def _agrupar_fechas_utc(
        lecturas: Sequence[LecturaEntrada],
    ) -> list[GrupoActivo[bytes]] | None:
        grupos: dict[str, list[Lectura[bytes]]] = {}
        for indice, lectura in enumerate(lecturas):
            fecha = lectura.fechaHora
            if fecha.tzinfo is None or fecha.tzinfo.utcoffset(None) != SIN_DESFASE:
                return None
            # datetime serializa año, mes, día, hora, minuto, segundo y microsegundo
            # en orden big-endian. Protocolo 3 excluye fold, irrelevante para UTC.
            clave = datetime.__reduce_ex__(fecha, 3)[1][0]
            activo = lectura.activoId
            grupo = grupos.get(activo)
            if grupo is None:
                grupo = []
                grupos[activo] = grupo
            grupo.append((indice, clave, lectura.valor, lectura.estadoReportado))
        return list(grupos.items())

    @staticmethod
    def _agrupar_fechas_compactas(
        lecturas: Sequence[LecturaEntrada],
    ) -> list[GrupoActivo[int]] | None:
        grupos: dict[str, list[Lectura[int]]] = {}
        for indice, lectura in enumerate(lecturas):
            fecha = lectura.fechaHora
            if fecha.tzinfo is None or fecha.tzinfo.utcoffset(None) is None:
                return None
            diferencia = fecha - EPOCA
            # Aritmética entera: conserva microsegundos incluso en fechas extremas.
            clave = ((diferencia.days * 86400 + diferencia.seconds) * 1000000
                     + diferencia.microseconds)
            activo = lectura.activoId
            grupo = grupos.get(activo)
            if grupo is None:
                grupo = []
                grupos[activo] = grupo
            grupo.append((indice, clave, lectura.valor, lectura.estadoReportado))
        return list(grupos.items())

    @staticmethod
    def _restaurar_fechas(
        resumen: ResumenActivo[Fecha], lecturas: Sequence[LecturaEntrada]
    ) -> ResumenActivo[datetime]:
        return {
            "activoId": resumen["activoId"],
            "cantidad": resumen["cantidad"],
            "minimo": resumen["minimo"],
            "maximo": resumen["maximo"],
            "media": resumen["media"],
            "cambios": [
                {"indice": c["indice"], "fechaHora": lecturas[c["indice"]].fechaHora,
                 "estado": c["estado"]}
                for c in resumen["cambios"]
            ],
        }

    def _ejecutar_particiones(
        self, particiones: Sequence[Particion[Fecha]]
    ) -> list[ResumenActivo[Fecha]]:
        executor = self._obtener_executor()
        return reunir(executor.map(procesar_particion, particiones))

    def _obtener_executor(self) -> Executor:
        with self._lock:
            if self._executor is None:
                contexto = multiprocessing.get_context("forkserver")
                self._executor = ProcessPoolExecutor(self.tope, mp_context=contexto)
            return self._executor

    def cerrar(self) -> None:
        with self._lock:
            if self._executor is not None:
                self._executor.shutdown(cancel_futures=True)
                self._executor = None
