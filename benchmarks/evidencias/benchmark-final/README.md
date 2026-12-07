# Benchmark de Telemetría

![Tiempo total de la petición](comparacion.png)

![Tabla comparativa](tabla-tiempo-total.png)

## Resultados finales

Tiempo total de la petición: medianas de cinco mediciones por configuración, en milisegundos. Solo se reemplazó 25.000 por la medición con base inicialmente vacía; el resto conserva sus valores anteriores.

| Lecturas | Secuencial / 1 | Paralelo / 2 | Paralelo / 4 |
|---:|---:|---:|---:|
| 100 | 442,99 | 321,35 | 387,86 |
| 1.000 | 900,95 | 1.186,10 | 586,47 |
| 5.000 | 1.730,78 | 2.237,69 | 1.552,87 |
| 25.000 | 4.005,91 | 4.496,93 | 3.873,09 |
| 30.000 | 6.679,29 | 7.415,13 | 6.462,65 |

## Método y entorno

- 75 muestras seleccionadas: cinco tamaños, tres configuraciones y cinco rondas. Un calentamiento por configuración, excluido junto con las comprobaciones previas.
- Carga de valores sintéticos reproducibles, semilla 2026, ocho activos reales verificados en Inventario; sin estadoReportado. Cada tamaño usa el mismo JSON en todas sus configuraciones.
- API y PostgreSQL locales; Inventario real remoto. Peticiones de una en una, con orden de configuraciones alternado.
- Windows 11, Intel Core i3-2100, dos núcleos físicos, cuatro hilos lógicos y 6,89 GiB de RAM. API en Docker Linux con 512 MiB y MAX_WORKERS=4; PostgreSQL con 256 MiB.
- API optimizada de la versión ec17017; hash del módulo ejecutado: a35ef09ed19f9f90d50ead341f8637408ad159ffd386017ba04495b651c466e6.
- Tres sesiones: 100, 1.000 y 5.000 de la primera; 30.000 de la segunda; 25.000 de la repetición con cero lecturas iniciales verificadas por SQL. La primera sesión se interrumpió por un 502 de Inventario antes de medir los tamaños grandes.
- La base de 25.000 no se vació entre peticiones; comprobaciones y calentamientos también insertan. Los demás tamaños conservaron sus mediciones con datos acumulados.
- metodo.json identifica las fuentes y condiciones; muestras.csv conserva las 75 mediciones sin request IDs ni tiempos internos. Las respuestas y cargas originales permanecen locales.

## Interpretación

Cuatro workers obtuvieron la menor mediana del tiempo total en cuatro de los cinco tamaños. Para 25.000, la mediana fue 3.873,09 ms frente a 4.005,91 ms secuenciales (3,32 % menos). Para 30.000 fue 6.462,65 ms frente a 6.679,29 ms (3,24 % menos). Con 100, el menor tiempo fue el paralelo con dos workers.

Estos resultados comparan la petición completa: envío, validación, Inventario, procesamiento, persistencia y lectura de la respuesta. No permiten atribuir toda la diferencia al paralelismo ni demostrar una tendencia solo por el tamaño. Hay variación del entorno, un proveedor remoto y estados iniciales distintos de la base; se presentan medianas, dispersión y p95 en resumen.csv. No se midió swap durante el benchmark.

## Regenerar gráfica y tabla

```powershell
python benchmarks/graficar.py --carpeta benchmarks/evidencias/benchmark-final
```

Para una nueva medición, seguir benchmarks/README.md y usar una carpeta de resultados nueva. Las pruebas simuladas verifican el cliente, no producen resultados de rendimiento del proyecto.
