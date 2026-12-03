# Optimización de la etapa de procesamiento

Se optimizó la preparación y el transporte de las lecturas hacia los procesos.
Las fechas UTC se envían como claves binarias cronológicas; otras zonas fijas
usan microsegundos enteros. Los workers conservan el mismo cálculo de estadísticas
y cambios. Las fechas de salida se recuperan de las lecturas originales.

## Comparación medida

Medianas de 21 llamadas por configuración a `ServicioTelemetria.procesar`.
El tiempo incluye agrupar, preparar, repartir, comunicar, calcular y reunir.
No es el tiempo total HTTP: en esta medición no se consulta Inventario ni PostgreSQL.

| Lecturas | Secuencial actual | Paralelo actual / 2 | Paralelo actual / 4 | Speedup actual / 2 | Speedup actual / 4 |
|---:|---:|---:|---:|---:|---:|
| 5.000 | 16,16 ms | 15,23 ms | 17,78 ms | 1,061 | 0,909 |
| 25.000 | 143,64 ms | 108,69 ms | 109,03 ms | 1,322 | 1,317 |
| 30.000 | 106,96 ms | 94,95 ms | 92,60 ms | 1,127 | 1,155 |

| Lecturas | Paralelo anterior / 2 | Paralelo optimizado / 2 | Paralelo anterior / 4 | Paralelo optimizado / 4 |
|---:|---:|---:|---:|---:|
| 5.000 | 33,59 ms | 15,23 ms | 35,82 ms | 17,78 ms |
| 25.000 | 243,71 ms | 108,69 ms | 259,61 ms | 109,03 ms |
| 30.000 | 238,58 ms | 94,95 ms | 211,89 ms | 92,60 ms |

En esta prueba, el paralelo optimizado superó al secuencial para 25.000 y 30.000
lecturas. Para 5.000, cuatro workers siguieron siendo más lentos. Más workers
no garantizan menor tiempo.

El algoritmo secuencial se conserva. Sus medianas anteriores también se guardan
en `resumen.json`; las diferencias entre ejecuciones del mismo algoritmo reflejan
variación del entorno. Por eso 30.000 puede registrar menos tiempo que 25.000
sin que eso demuestre una tendencia al aumentar el tamaño.

## Verificación y alcance

- 378 muestras: tres tamaños, dos versiones, tres configuraciones y 21 rondas.
- Orden de configuraciones alternado con semilla 2026 y un calentamiento previo.
- Se comprobó igualdad exacta de los resúmenes en cada llamada.
- Carga sintética con ocho activos, fechas UTC crecientes y sin estados reportados;
  prefijos del mismo lote de 30.000. No se alteró la carga para añadir trabajo artificial.
- Pruebas de la API: 43 correctas, incluidas precisión de microsegundos, fechas
  extremas, offsets, restauración de fechas y peticiones concurrentes.
- Import-linter: los dos contratos de capas se mantienen.
- Docker Linux, Python 3.13.18, host con dos núcleos físicos y cuatro hilos.
  El comparador tuvo un límite de 768 MiB porque mantuvo ambos pools simultáneamente.
- `metodo.json` registra los hashes de código y datos y la versión anterior.
- `muestras.csv` conserva cada tiempo; `resumen.csv` y `resumen.json` las medianas.

Estos resultados son evidencia de la etapa de procesamiento en este equipo y esta
carga, no una garantía de aceleración para todos los tamaños o equipos. Los resultados
históricos del benchmark completo se conservan sin sobrescribirlos. Para evaluar
la API de extremo a extremo hay que hacer una nueva ejecución del benchmark HTTP
contra la imagen actualizada.
