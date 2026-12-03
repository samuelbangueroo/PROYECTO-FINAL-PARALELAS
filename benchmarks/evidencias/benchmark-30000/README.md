# Benchmark de Telemetría

![Benchmark de Telemetría](comparacion.png)

Comparación de 100, 1.000, 5.000, 25.000 y 30.000 lecturas. El lote de 15.000
se excluye de esta gráfica. Solo se publican resultados agregados del benchmark;
las respuestas individuales y los datos preparados para EC2 permanecen locales.

## Resultados de 30.000 lecturas

| Configuración | Mediana de la petición completa | Mediana de procesamiento | Speedup de la petición | Speedup de procesamiento |
|---|---:|---:|---:|---:|
| Secuencial / 1 | 7.501,492 ms | 134 ms | 1,000 | 1,000 |
| Paralelo / 2 | 10.214,076 ms | 553 ms | 0,734 | 0,242 |
| Paralelo / 4 | 9.843,308 ms | 265 ms | 0,762 | 0,506 |

Speedup = mediana secuencial / mediana de la configuración. Para este lote,
secuencial fue más rápido en ambas métricas. Con dos workers la petición tardó
un 36,16 % más que la secuencial; con cuatro workers, un 31,22 % más.
`calculos-30000.json` conserva las fórmulas y los valores sin redondear.

## Método y procedencia

- Carga sintética: ocho activos existentes, semilla 2026 y fechas crecientes.
- Un calentamiento y cinco mediciones por configuración; orden alternado.
- Los cuatro primeros tamaños son de `ejecucion-20261202-234751`.
- El lote de 30.000 se midió después, en `lote-30000-20261203`, con 829.824 filas
  iniciales en la base. Los cinco tamaños no se ejecutaron en una única sesión.
- Total publicado: 75 muestras medidas, 60 originales y 15 adicionales.
- API y PostgreSQL locales; Inventario real remoto. La red externa influye en el
  tiempo total de la petición.
- Host: dos núcleos físicos, cuatro hilos lógicos, 6,89 GiB de RAM y Windows 11.
  Docker Linux disponía de cuatro CPUs lógicas y aproximadamente 3,28 GiB de RAM.
- API: 512 MiB y MAX_WORKERS=4. PostgreSQL: 256 MiB.
- El tiempo de procesamiento excluye Inventario y persistencia; incluye agrupar,
  particionar, procesar y reunir. El tiempo total de la petición incluye esas dependencias.
- No se incluyó estadoReportado ni se midieron clientes simultáneos.
- La diferencia de tiempos totales no permite atribuir una mejora a un componente
  concreto sin medirlo por separado. Los datos no demuestran aceleración del cálculo paralelo.

## Archivos y reproducción

`resumen.csv` y `resumen.json` contienen la comparación y la ejecución de origen
por fila. `resumen-original.json` y `resumen-30000.json` conservan las estadísticas
originales; sus hashes están en `fuentes.json`. La gráfica se publica en PNG y SVG.

Para generar la carga de 30.000 de nuevo, usando una carpeta nueva:

```powershell
python benchmarks/benchmark.py preparar --activos benchmarks/activos.inventario.json --tamanos 30000 --workers 2 4 --max-workers 4 --repeticiones 5 --calentamientos 1 --semilla 2026 --salida benchmarks/resultados/reproduccion-30000
```

SHA-256 esperado de datos/lote-30000.json:
`72a25f71614d4222ebcc19cfa4659c9ca53f82abd022728a7a7c4e52fc84ba56`.
Su reproducción se comprobó antes de publicar estas evidencias.
