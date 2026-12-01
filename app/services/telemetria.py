from dataclasses import dataclass
from datetime import datetime
from time import perf_counter

from app.clients.activos import Activo, CambioEstado, ClienteActivos
from app.core.tipos import TipoActivo
from app.repositories.telemetria import FiltrosLecturas, RepositorioTelemetria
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


class ServicioTelemetria:
    def __init__(self, repositorio: RepositorioTelemetria, activos: ClienteActivos) -> None:
        self.repositorio = repositorio
        self.activos = activos

    def registrar(self, lote: LoteTelemetria) -> ResultadoLote:
        inicio = perf_counter()
        inventario = self.activos.consultar([lectura.activoId for lectura in lote.lecturas])
        validas = []
        invalidos = set()
        for lectura in lote.lecturas:
            activo = inventario.get(lectura.activoId)
            if activo is None or activo.plantaId != lectura.plantaId:
                invalidos.add(lectura.activoId)
            else:
                validas.append(lectura)

        self._enviar_cambios(validas, inventario)
        if validas:
            self.repositorio.guardar(validas)
        return ResultadoLote(
            recibidas=len(lote.lecturas),
            procesadas=len(validas),
            descartadas=len(lote.lecturas) - len(validas),
            activosInvalidos=sorted(invalidos) or None,
            metricas=MetricasProcesamiento(
                modo="secuencial",
                workers=1,
                elementos=len(validas),
                duracionMs=int((perf_counter() - inicio) * 1000),
            ),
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