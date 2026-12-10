# Evidencias de integración entre servicios

Capturas originales proporcionadas por el equipo para la sustentación. Se conservan sin modificar sus píxeles. La diapositiva 10 permite seleccionar y ampliar cada imagen; el HTML las incluye para funcionar sin internet.

| Captura | Qué muestra | Fecha del registro |
|---|---|---|
| [Proveedor Inventario](assets/proveedor-inventario.png) | POST `/activos/consulta` y `/activos/actualizaciones-estado`, estado 200 | 03/12/2026 UTC |
| [Consumidor Equipo 4](assets/consumidor-equipo-4.png) | GET `/telemetria/PL-071` y otras plantas, `equipoConsumidor: equipo-4`, estado 200 | 03/12/2026 UTC |
| [Consumidor Equipo 5](assets/consumidor-equipo-5.png) | GET `/telemetria/PL-002`, `equipoConsumidor: equipo-5`, estado 200 | 08/12/2026 UTC |

En la captura de Inventario aparece una consulta de las 07:56:52 UTC con prefijo de requestId `49501a7c`. La [evidencia del cliente](../../floci/evidencia-sprint2.txt) conserva `49501a7c-c04a-4b41-869e-64bee0760172` para una consulta a Inventario con respuesta 200. La imagen original está recortada en el extremo derecho y no muestra el requestId completo ni una identificación de consumidor visible.

Los registros de Telemetría identifican explícitamente a los equipos 4 y 5. Estas capturas no muestran solicitudes del equipo 3 ni bastan para identificar por sí solas la ubicación de ejecución de todos los clientes. No son una prueba nueva ejecutada durante esta actualización.
