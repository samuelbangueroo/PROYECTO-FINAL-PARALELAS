from dataclasses import dataclass
from datetime import datetime
from time import perf_counter

from app.clients.activos import Activo, CambioEstado, ClienteActivos
from app.core.tipos import Modo, TipoActivo
from app.repositories.telemetria import FiltrosLecturas, RepositorioTelemetria
from app.services.procesamiento import (
    Particionador,
    ProcesadorSecuencial,
    ResumenActivo,
    WorkerPool,
)
from app.schemas.telemetria import (
    LecturaTelemetria,
    LoteTelemetria,
    MetricasProcesamiento,
    ResultadoLote,
)


@dataclass(frozen=True)
class ConsultaLecturas:
    """Lo que pide el cliente de la API; el servicio lo traduce a FiltrosLecturas."""

    planta_id: str
    desde: datetime | None
    hasta: datetime | None
    activo_id: str | None
    tipo_activo: TipoActivo | None
    metrica: str | None


@dataclass(frozen=True)
class Procesamiento:
    """Resultado de la etapa de procesamiento (lo que reúne el hilo principal)."""

    modo: Modo
    workers: int  # workers efectivamente usados
    elementos: int  # lecturas válidas procesadas
    duracion_ms: int
    resumenes: list[ResumenActivo]  # por activo, ordenado por activoId


class ServicioTelemetria:
    """TelemetriaService del DAS: coordina validación, procesamiento y guardado."""

    def __init__(
        self,
        repositorio: RepositorioTelemetria,
        activos: ClienteActivos,
        pool: WorkerPool | None = None,
    ) -> None:
        self.repositorio = repositorio
        self.activos = activos
        self.pool = pool if pool is not None else WorkerPool(tope=2)
        self.secuencial = ProcesadorSecuencial()

    def registrar(
        self, lote: LoteTelemetria, modo: Modo = "paralelo", workers: int | None = None
    ) -> ResultadoLote:
        inventario = self.activos.consultar([lectura.activoId for lectura in lote.lecturas])
        validas = []
        invalidos = set()
        for lectura in lote.lecturas:
            activo = inventario.get(lectura.activoId)
            if activo is None or activo.plantaId != lectura.plantaId:
                invalidos.add(lectura.activoId)
            else:
                validas.append(lectura)

        procesamiento = self.procesar(validas, modo, workers)
        self._enviar_cambios(validas, inventario)
        if validas:
            # Solo el hilo principal guarda, en una transacción (todo o nada).
            self.repositorio.guardar(validas)
        return ResultadoLote(
            recibidas=len(lote.lecturas),
            procesadas=len(validas),
            descartadas=len(lote.lecturas) - len(validas),
            activosInvalidos=sorted(invalidos) or None,
            metricas=MetricasProcesamiento(
                modo=procesamiento.modo,
                workers=procesamiento.workers,
                elementos=procesamiento.elementos,
                duracionMs=procesamiento.duracion_ms,
            ),
        )

    def procesar(
        self, validas: list[LecturaTelemetria], modo: Modo, workers: int | None
    ) -> Procesamiento:
        """Particiona, procesa y reúne las lecturas válidas.

        Métricas:
        - ``duracion_ms``: solo esta etapa (preparar y particionar los datos,
          procesar y reunir), medida con ``perf_counter``. No incluye leer la
          petición, consultar Inventario, enviarle cambios ni guardar.
        - ``elementos``: cantidad de lecturas válidas procesadas.
        - ``workers``: en secuencial siempre 1; en paralelo,
          ``min(pedidos o el valor por defecto, cantidad de activos, tope)``.
        """
        inicio = perf_counter()
        grupos = Particionador.agrupar(
            (l.activoId, (i, l.fechaHora, l.valor, l.estadoReportado))
            for i, l in enumerate(validas)
        )
        if not grupos:
            # Nada válido que procesar: no se lanza el pool. El contrato exige workers >= 1.
            resumenes, usados = [], 1
        elif modo == "secuencial":
            resumenes, usados = self.secuencial.procesar(grupos), ProcesadorSecuencial.workers
        else:
            n = self.pool.workers_efectivos(workers, len(grupos))
            particiones = Particionador.repartir(grupos, n)
            resumenes, usados = self.pool.procesar(particiones), len(particiones)
        return Procesamiento(
            modo=modo,
            workers=usados,
            elementos=len(validas),
            duracion_ms=int((perf_counter() - inicio) * 1000),
            resumenes=resumenes,
        )

    def _enviar_cambios(
        self, lecturas: list[LecturaTelemetria], inventario: dict[str, Activo]
    ) -> None:
        estados = {id_activo: activo.estado for id_activo, activo in inventario.items()}
        bloque: list[CambioEstado] = []
        ids_bloque: set[str] = set()
        for lectura in sorted(lecturas, key=lambda item: item.fechaHora):
            id_activo = lectura.activoId
            estado = lectura.estadoReportado
            if (
                estado is None
                or lectura.fechaHora < inventario[id_activo].actualizadoEn
                or estado == estados[id_activo]
            ):
                continue
            if id_activo in ids_bloque or len(bloque) == 100:
                self.activos.actualizar_estados(bloque)
                bloque = []
                ids_bloque.clear()
            bloque.append(CambioEstado(id=id_activo, estado=estado, actualizadoEn=lectura.fechaHora))
            ids_bloque.add(id_activo)
            estados[id_activo] = estado
        if bloque:
            self.activos.actualizar_estados(bloque)

    def consultar(
        self, consulta: ConsultaLecturas, *, offset: int, limite: int
    ) -> tuple[list[LecturaTelemetria], int | None]:
        filtros = FiltrosLecturas(
            planta_id=consulta.planta_id,
            desde=consulta.desde,
            hasta=consulta.hasta,
            activos_ids=self._resolver_activos(consulta),
            metrica=consulta.metrica,
        )
        # Pedir una fila adicional evita una consulta de conteo.
        lecturas = self.repositorio.consultar(filtros, offset=offset, limite=limite + 1)
        siguiente = offset + limite if len(lecturas) > limite else None
        return lecturas[:limite], siguiente

    def _resolver_activos(self, consulta: ConsultaLecturas) -> list[str] | None:
        """None = sin filtro por activo; lista vacía = nada puede coincidir."""
        ids = None
        if consulta.tipo_activo is not None:
            ids = self.activos.ids_por_tipo(consulta.planta_id, consulta.tipo_activo)
        if consulta.activo_id is not None:
            ids = [consulta.activo_id] if ids is None or consulta.activo_id in ids else []
        return ids