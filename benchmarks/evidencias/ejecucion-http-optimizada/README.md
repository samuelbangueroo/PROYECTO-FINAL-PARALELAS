# Benchmark de Telemetría

![Benchmark de Telemetría](comparacion.png)

Medianas de cinco mediciones por configuración. Todos los tiempos están en milisegundos.

| Lecturas | Modo | Workers | Tiempo total de la petición (ms) | Procesamiento (ms) |
|---:|---|---:|---:|---:|
| 100 | secuencial | 1 | 442,99 | 0,00 |
| 100 | paralelo | 2 | 321,35 | 3,00 |
| 100 | paralelo | 4 | 387,86 | 10,00 |
| 1.000 | secuencial | 1 | 900,95 | 5,00 |
| 1.000 | paralelo | 2 | 1.186,10 | 11,00 |
| 1.000 | paralelo | 4 | 586,47 | 8,00 |
| 5.000 | secuencial | 1 | 1.730,78 | 19,00 |
| 5.000 | paralelo | 2 | 2.237,69 | 39,00 |
| 5.000 | paralelo | 4 | 1.552,87 | 23,00 |
| 25.000 | secuencial | 1 | 6.861,31 | 128,00 |
| 25.000 | paralelo | 2 | 9.215,46 | 172,00 |
| 25.000 | paralelo | 4 | 7.298,80 | 115,00 |
| 30.000 | secuencial | 1 | 6.679,29 | 117,00 |
| 30.000 | paralelo | 2 | 7.415,13 | 111,00 |
| 30.000 | paralelo | 4 | 6.462,65 | 80,00 |

## Procedencia y límites

- 75 mediciones: 100, 1.000, 5.000, 25.000 y 30.000 lecturas; secuencial, paralelo/2 y paralelo/4.
- API optimizada ec17017, comprobada por hash del código en el contenedor. Dos núcleos físicos y cuatro hilos lógicos.
- API local de 512 MiB y MAX_WORKERS=4; PostgreSQL de 256 MiB, con datos acumulados y sin limpiar la base.
- Inventario real remoto; lecturas sintéticas reproducibles con ocho activos existentes y semilla 2026, sin estadoReportado.
- La primera sesión terminó con HTTP 502 de Inventario al calentar 25.000. Se conservan sus 45 mediciones completas de 100, 1.000 y 5.000; un nuevo plan completó las 30 de 25.000 y 30.000.
- Un calentamiento por configuración y cinco rondas medidas, con orden alternado. Los calentamientos y comprobaciones quedan fuera de las medianas.
- El tiempo total incluye red, Inventario y persistencia; procesamiento incluye preparación y comunicación entre procesos.
- Los resultados de esta ejecución pueden diferir del comparador aislado: la API comparte recursos con PostgreSQL y otros procesos.
- metodo.json registra fuentes, tamaños y hashes de los lotes. muestras.csv conserva las 75 mediciones sin request IDs; las respuestas completas permanecen locales.

Regenerar la gráfica: `python benchmarks/graficar.py --carpeta benchmarks/evidencias/ejecucion-http-optimizada`.
