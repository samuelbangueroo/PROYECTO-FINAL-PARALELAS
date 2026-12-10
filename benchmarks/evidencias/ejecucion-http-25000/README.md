# Benchmark de Telemetría

![Benchmark de Telemetría](comparacion.png)

![Tabla comparativa](tabla-comparativa.png)

Solo se sustituyeron los resultados de 25.000 lecturas. Los demás tamaños conservan exactamente sus valores anteriores.

| Lecturas | Modo | Workers | Tiempo total (ms) | Procesamiento (ms) |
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
| 25.000 | secuencial | 1 | 4.005,91 | 66,00 |
| 25.000 | paralelo | 2 | 4.496,93 | 84,00 |
| 25.000 | paralelo | 4 | 3.873,09 | 75,00 |
| 30.000 | secuencial | 1 | 6.679,29 | 117,00 |
| 30.000 | paralelo | 2 | 7.415,13 | 111,00 |
| 30.000 | paralelo | 4 | 6.462,65 | 80,00 |


Se usó exactamente la misma carga JSON de 25.000 de la medición anterior, con ocho activos reales y valores sintéticos, sin estadoReportado. API y PostgreSQL locales; Inventario real remoto. metodo.json documenta recursos, volumen, hash del código y hash de la carga.

Las medianas corresponden a cinco mediciones por configuración.
