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
from datetime import datetime
from threading import Lock
from typing import TypedDict

# (indice en el lote, fechaHora, valor, estadoReportado o None)
Lectura = tuple[int, datetime, float, str | None]
# (activoId, lecturas del activo)
GrupoActivo = tuple[str, list[Lectura]]
Particion = list[GrupoActivo]


class CambioDetectado(TypedDict):
    indice: int  # posición de la lectura en el lote recibido
    fechaHora: datetime
    estado: str


class ResumenActivo(TypedDict):
    activoId: str
    cantidad: int
    minimo: float
    maximo: float
    media: float
    cambios: list[CambioDetectado]


# ---------------------------------------------------------------- Worker ----


def procesar_particion(particion: Particion) -> list[ResumenActivo]:
    """Trabajo de un worker sobre su partición. Pura: sin E/S ni estado global.

    Por cada activo:
    - ordena sus lecturas por ``fechaHora`` (empate: orden de llegada);
    - si traen ``estadoReportado``, colapsa las rachas consecutivas del mismo
      estado y conserva la primera lectura de cada racha. Las lecturas sin
      estado no cortan la racha. La primera racha también cuenta como cambio:
      aquí no se compara con el estado vigente en Inventario;
    - calcula cantidad, mínimo, máximo y media de ``valor``.
    """
    resultados: list[ResumenActivo] = []
    for activo_id, lecturas in particion:
        ordenadas = sorted(lecturas, key=lambda lectura: (lectura[1], lectura[0]))
        cambios: list[CambioDetectado] = []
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
    def agrupar(lecturas: Iterable[tuple[str, Lectura]]) -> list[GrupoActivo]:
        grupos: dict[str, list[Lectura]] = {}
        for activo_id, lectura in lecturas:
            grupos.setdefault(activo_id, []).append(lectura)
        return list(grupos.items())

    @staticmethod
    def repartir(grupos: Sequence[GrupoActivo], n: int) -> list[Particion]:
        """Greedy LPT: asigna los grupos de mayor a menor a la partición con menos
        lecturas. Un activo nunca se divide. Devuelve como máximo ``n`` particiones,
        sin particiones vacías (``min(n, len(grupos))``)."""
        n = max(1, min(n, len(grupos)))
        particiones: list[Particion] = [[] for _ in range(n)]
        carga = [(0, i) for i in range(n)]  # heap de (lecturas asignadas, partición)
        # Empate de tamaño: por activoId, para que el reparto sea determinista.
        for grupo in sorted(grupos, key=lambda g: (-len(g[1]), g[0])):
            lecturas, i = heapq.heappop(carga)
            particiones[i].append(grupo)
            heapq.heappush(carga, (lecturas + len(grupo[1]), i))
        return [p for p in particiones if p]


def reunir(resultados: Iterable[list[ResumenActivo]]) -> list[ResumenActivo]:
    """Une los resultados de las particiones en orden por activoId (determinista)."""
    return sorted((r for parte in resultados for r in parte), key=lambda r: r["activoId"])


# ---------------------------------------------------- Procesador Secuencial ----


class ProcesadorSecuencial:
    """Línea base: la misma función sobre una sola partición con todo el lote."""

    workers = 1

    def procesar(self, grupos: Sequence[GrupoActivo]) -> list[ResumenActivo]:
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

    def procesar(self, particiones: Sequence[Particion]) -> list[ResumenActivo]:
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
