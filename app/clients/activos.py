import json
import logging
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pydantic import BaseModel, Field, ValidationError

from app.core.tipos import EstadoReportado, TipoActivo
from app.schemas.telemetria import FechaRFC3339, Identificador

logger = logging.getLogger("uvicorn.error")


class InventarioNoDisponible(Exception):
    """Inventario no respondió conforme al contrato."""


class Activo(BaseModel):
    id: Identificador
    plantaId: Identificador
    estado: EstadoReportado
    actualizadoEn: FechaRFC3339


class CambioEstado(BaseModel):
    id: Identificador
    estado: EstadoReportado
    actualizadoEn: FechaRFC3339
    origen: Literal["telemetria"] = "telemetria"


class ResultadoConsulta(BaseModel):
    encontrados: list[Activo]
    desconocidos: list[Identificador]


class ResultadoCambio(BaseModel):
    id: Identificador
    resultado: Literal[
        "actualizado", "sin_cambios", "anterior", "conflicto",
        "transicion_invalida", "desconocido",
    ]


class ResultadoCambios(BaseModel):
    resultados: list[ResultadoCambio]


class PaginaActivos(BaseModel):
    datos: list[Activo]
    total: int = Field(ge=0)


class ClienteActivos:
    def __init__(self, url: str, timeout: float = 5.0) -> None:
        self.url = url.rstrip("/")
        self.timeout = timeout

    def consultar(self, ids: list[str]) -> dict[str, Activo]:
        encontrados = {}
        ids = list(dict.fromkeys(ids))
        ruta = "/activos/consulta"
        for inicio in range(0, len(ids), 200):
            bloque = ids[inicio:inicio + 200]
            respuesta = self._solicitar(ResultadoConsulta, ruta, {"ids": bloque})
            devueltos = [a.id for a in respuesta.encontrados] + respuesta.desconocidos
            if sorted(devueltos) != sorted(bloque):
                raise InventarioNoDisponible(f"POST {ruta} devolvió IDs distintos a los solicitados.")
            encontrados.update((a.id, a) for a in respuesta.encontrados)
        return encontrados

    def actualizar_estados(self, cambios: list[CambioEstado]) -> None:
        ruta = "/activos/actualizaciones-estado"
        respuesta = self._solicitar(
            ResultadoCambios, ruta, {"cambios": [c.model_dump(mode="json") for c in cambios]}
        )
        if [r.id for r in respuesta.resultados] != [c.id for c in cambios]:
            raise InventarioNoDisponible(f"POST {ruta} devolvió resultados inesperados.")
        for resultado in respuesta.resultados:
            if resultado.resultado in {"conflicto", "transicion_invalida", "desconocido"}:
                logger.warning("Inventario rechazó el cambio de %s: %s", resultado.id, resultado.resultado)

    def ids_por_tipo(self, planta_id: str, tipo: TipoActivo) -> list[str]:
        ids = []
        while True:
            query = urlencode({"plantaId": planta_id, "tipo": tipo, "limit": 100, "offset": len(ids)})
            pagina = self._solicitar(PaginaActivos, f"/activos?{query}")
            ids.extend(a.id for a in pagina.datos)
            if not pagina.datos or len(ids) >= pagina.total:
                return ids

    def _solicitar[T: BaseModel](self, esquema: type[T], ruta: str, body: dict | None = None) -> T:
        metodo = "POST" if body is not None else "GET"
        if not self.url:
            raise InventarioNoDisponible("Falta configurar INVENTARIO_URL.")
        headers = {"X-Equipo-Consumidor": "equipo-2", "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        try:
            peticion = Request(self.url + ruta, data=data, headers=headers, method=metodo)
            with urlopen(peticion, timeout=self.timeout) as respuesta:
                return esquema.model_validate_json(respuesta.read())
        except HTTPError as exc:
            exc.close()
            raise InventarioNoDisponible(f"{metodo} {ruta} respondió {exc.code}.") from exc
        except ValidationError as exc:
            raise InventarioNoDisponible(f"{metodo} {ruta} devolvió una respuesta inválida.") from exc
        except (URLError, OSError, ValueError) as exc:
            raise InventarioNoDisponible(f"{metodo} {ruta} no pudo completarse.") from exc
