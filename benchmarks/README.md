# Benchmark local · Procesamiento secuencial y paralelo

La [comparación final de tiempo total](evidencias/benchmark-final/README.md)
incluye 100, 1.000, 5.000, 25.000 y 30.000 lecturas. Solo el lote de 25.000
se sustituyó por una medición con base inicialmente vacía; los demás resultados
se conservan. Se documentan las sesiones y sus condiciones por separado.

El benchmark mide únicamente el tiempo total de la petición, desde el envío del
lote hasta la lectura completa de la respuesta. Los resúmenes, el informe y la
gráfica comparan esta duración entre secuencial y paralelo; no comparan tiempos internos.

La API ya implementa ambas versiones con la misma función de procesamiento:
secuencial en el hilo de la petición y paralelo con un pool persistente de procesos.
El script principal solo
usa la biblioteca estándar de Python; usa Python 3.13 o superior, como el proyecto.

La [comparación publicada con 30.000 lecturas](evidencias/benchmark-30000/README.md)
incluye la gráfica, las mediciones, los cálculos de speedup y su procedencia.
Se excluye el lote de 15.000 de esa gráfica. El lote de 30.000 se midió en una
ejecución posterior, con datos acumulados; esa diferencia queda documentada.

## Estado de la integración

Actualizado para `84421b5` (PR #19; procesamiento integrado por vzamudio en PR #18).
`workers` efectivo es `min(pedidos, activos válidos distintos, MAX_WORKERS)`.
El tope de la API es 2 por defecto y cada activo completo va a una sola partición.
Por eso el benchmark pide 2 workers por defecto y rechaza lotes con menos activos
distintos que workers pedidos. Muchas lecturas de un solo activo no bastan.

Se volvió a verificar el Inventario publicado el 2 de diciembre de 2026 (hora Colombia),
versión `d741e1bffedddbc45756412e815f9515b87c38e5`. La restricción al cuerpo de
ejemplo ya está resuelta: `/activos/consulta` devuelve 200 con IDs del catálogo.
Se verificaron 201 activos en bloques de 200 y 1, sin desconocidos ni diferencias
de planta. Una consulta mixta también identificó correctamente un ID inexistente.
El catálogo informa 1270 activos. Los códigos HTTP, versión y request IDs están en
[evidencias/inventario.json](evidencias/inventario.json).
Esta comprobación solo leyó Inventario; no ingirió lecturas ni actualizó estados,
y no constituye un benchmark de Telemetría ni comprueba actualizaciones de estado.
`/health` de Telemetría solo comprueba PostgreSQL; no demuestra que Inventario esté disponible.

Hay dos fuentes de carga, declaradas en el plan y en el informe:

- Generada: valores sintéticos reproducibles, incluso si los IDs son reales.
- Archivo: lecturas importadas sin inventar ni duplicar registros para aumentar
  tamaños. Importar un archivo no demuestra su origen real: documenta de dónde
  salió y conserva la exportación con su hash SHA-256.

Una medición sin simulaciones requiere API, PostgreSQL e Inventario reales.
Una medición además sin lecturas sintéticas requiere una exportación real.
Los resultados históricos conservan sus columnas originales; las nuevas ejecuciones
solo resumen el tiempo total de la petición.

## Importar lecturas existentes sin generar datos

Exporta un JSON con la forma `{"lecturas":[...]}` y los campos del POST:
`plantaId`, `activoId`, `fechaHora`, `metrica`, `valor`, `unidad`.
El importador exige esos seis campos y rechaza `estadoReportado` para mantener
este ensayo limitado a ingesta, sin solicitar cambios de estado a Inventario.
No exportes identificadores internos de PostgreSQL. La API valida el contrato.

~~~powershell
python benchmarks/benchmark.py preparar --lecturas ruta/a/exportacion.json --tamanos 100 1000 5000 --workers 2 --salida benchmarks/resultados/archivo-01
~~~

Necesitas al menos 5000 registros para esos tamaños. Se usa el prefijo de cada
tamaño conservando valores y orden; cada prefijo debe tener al menos 2 activos
distintos. No se crean IDs ni se mezclan datos generados para completar el archivo.
La comparación reutiliza cada lote en todas las rondas, como la carga generada.
Esto inserta de nuevo sus lecturas en la base local de benchmark.

## 1. Preparar desde ahora

Desde la raíz del repositorio:

~~~powershell
python benchmarks/benchmark.py preparar --salida benchmarks/resultados/preparacion
~~~

Genera lotes de 100, 1000 y 5000 lecturas, hashes SHA-256, plan de medición,
características del computador e informe marcado PREPARADO_SIN_MEDIR.
No hace peticiones HTTP ni inventa resultados.

Los dos activos de activos.ejemplo.json vienen de la demo. Para usar IDs consultados
en el Inventario publicado, utiliza [activos.inventario.json](activos.inventario.json):
incluye ocho IDs y plantas verificados en la comprobación anterior. Revalídalos antes
de medir si cambia el catálogo. Usar estos IDs mantiene los valores generados como
sintéticos; no los convierte en lecturas reales de sensores.

Para una nueva ejecución:

~~~powershell
python benchmarks/benchmark.py preparar --activos benchmarks/activos.inventario.json --tamanos 100 1000 5000 --workers 2 --repeticiones 5 --calentamientos 1 --salida benchmarks/resultados/medicion-01
~~~

Usa una carpeta nueva cada vez y conserva sus lotes sin modificarlos.
Cada lote debe tener al menos tantos activos distintos como el máximo de workers pedido.
Las lecturas no incluyen estadoReportado para no modificar estados de Inventario.

## 2. Acuerdo con las personas 1 y 2

- Todos los IDs deben existir y pertenecer a las plantas indicadas, sin descartes.
- POST /telemetria?modo=secuencial&workers=1 debe ejecutar la línea base.
- POST /telemetria?modo=paralelo&workers=2 debe ejecutar realmente el paralelo.
- La respuesta mantiene los conteos y el objeto metricas del contrato.
- modo y workers reportan lo ejecutado, no solo lo solicitado.
- El benchmark valida modo, workers, elementos y conteos de la respuesta.
- Las pruebas de la API verifican el contenido persistido y los efectos, además
  de los conteos. El benchmark HTTP no puede demostrar por sí solo esos aspectos.

El script exige que modo y workers ejecutados coincidan exactamente con lo pedido.
Si la API limita 4 workers a 2, queda PENDIENTE; no presenta dos configuraciones
idénticas como una comparación de 2 y 4 procesos.

## 3. Entorno local de pruebas

Abre Docker Desktop, configura el .env del proyecto y arranca API y PostgreSQL
locales, por ejemplo:

~~~powershell
docker compose up -d --build
docker compose ps
~~~

El pool usa `forkserver`: ejecuta la API en contenedores Linux, también en Windows.
Para comparar 2 y 4 workers necesitas al menos 4 activos válidos en cada lote y
configurar el tope de la API. El Compose base no transmite `MAX_WORKERS` del host;
este override sí lo hace. Ajusta la memoria según los recursos disponibles:

~~~powershell
$env:BENCHMARK_MAX_WORKERS = "4"
$env:BENCHMARK_API_MEM_LIMIT = "512m"
docker compose -f docker-compose.yml -f benchmarks/compose.benchmark.yml up -d --build
python benchmarks/benchmark.py preparar --lecturas ruta/a/exportacion.json --tamanos 100 1000 5000 --workers 2 4 --max-workers 4 --salida benchmarks/resultados/archivo-4workers
~~~

`--max-workers` documenta el tope esperado; no cambia la configuración del servidor.
Los valores anteriores son configuración del ensayo, no evidencia de memoria medida.

La ingesta inserta datos, incluidas comprobaciones y calentamientos. Usa una base
de pruebas separada de datos importantes. El script no borra bases ni volúmenes.
Registra el estado inicial y acuerda un procedimiento para restaurarlo antes de
repetir una ejecución completa.

El enunciado pide benchmarks locales. El script rechaza direcciones públicas
como EC2, incluso si el cliente corre en tu computador. Inventario también debe
ser local para que toda la plataforma medida lo sea. Si aún usan Inventario
simulado, decláralo como limitación del benchmark preliminar.

Registra el commit y los recursos de la API, CPU/RAM asignadas a Docker y entorno
de Inventario. El script detecta el equipo del cliente, no la asignación de Docker.
Entre repeticiones se acumulan filas: el orden alternado reduce el sesgo del orden
fijo, pero no elimina los efectos del crecimiento de la base.

## 4. Ejecutar el benchmark local

Después de confirmar los activos con Inventario:

~~~powershell
python benchmarks/benchmark.py ejecutar --plan benchmarks/resultados/medicion-01/plan.json --url http://127.0.0.1:8080 --confirmar-activos --nota-entorno "API commit PENDIENTE; Docker local; Inventario local; estado inicial documentado"
~~~

Cambia la nota por datos reales. Puedes añadir --nucleos-fisicos 4 si ese es el
número real de núcleos físicos de tu procesador. Se detectan hilos lógicos y RAM.

Primero consulta /health y comprueba cada configuración con un lote pequeño.
Si la API informa secuencial cuando se pide paralelo, cambia los workers pedidos,
descarta lecturas, falla Inventario o falla la base, termina PENDIENTE con código de salida 2.
Conserva respuestas parciales pero no genera una tabla comparativa completa.
No reintenta automáticamente los POST: podrían haberse guardado antes del error.

Después realiza un calentamiento y cinco rondas medidas por configuración.
Las peticiones van una a una; se mide cuánto tarda cada petición completa,
desde el envío hasta recibir la respuesta. No es un ensayo de clientes simultáneos.

## 5. Evidencias e informe

En la carpeta del plan se generan:

| Archivo | Contenido |
|---|---|
| estado.json | Preparado, en ejecución, pendiente o completado |
| entorno.json | Hardware, cliente y nota del entorno de la API |
| datos/*.json y plan.json | Datos exactos y configuración reproducible |
| salud.json | Disponibilidad antes de medir |
| respuestas.jsonl | Respuestas y request IDs de todas las fases |
| muestras.csv | Peticiones medidas de una comparación completa |
| resumen.csv y resumen.json | Medianas, promedio, desviación, p95 HTTP y speedup |
| informe.md | Borrador de informe con resultados y límites |
| comparacion.png | Gráfica opcional |
| tabla-tiempo-total.png | Tabla comparativa en imagen, generada junto con la gráfica |

El tiempo total de la petición incluye envío, validación, Inventario, procesamiento,
guardado y lectura de respuesta. En los archivos se conserva el prefijo `http_`:
`http_ms` por muestra, `http_mediana_ms`, `http_promedio_ms`, `http_desviacion_ms`,
`http_p95_ms` y `speedup_http` en el resumen. La gráfica tiene un solo panel.
Las respuestas originales se conservan completas como evidencia en `respuestas.jsonl`;
si incluyen `duracionMs`, el benchmark no lo usa para calcular resultados.
Speedup = mediana secuencial / mediana paralela. Si es menor que 1, la versión
paralela fue más lenta y debe reportarse así. Un tiempo total igual a cero
no permite calcular su speedup.

Para generar la gráfica de una ejecución completada:

~~~powershell
python -m pip install matplotlib
python benchmarks/graficar.py --carpeta benchmarks/resultados/medicion-01
~~~

El mismo comando genera `comparacion.png` y `tabla-tiempo-total.png`, con las
medianas del tiempo total para secuencial y las configuraciones paralelas medidas.

Completa las conclusiones del informe con lo observado y la estrategia que
explique la persona 2. Adjunta evidencia de memoria durante las mediciones
(docker stats, Administrador de tareas u otra herramienta).

## 6. Verificar los scripts sin API ni Docker

~~~powershell
python -m unittest discover -s benchmarks/tests -v
~~~

Estas pruebas usan un servidor simulado. Sus tiempos NO son resultados del proyecto.
Los resultados generados están fuera de Git. Conserva una copia de la carpeta
completa para entregar o incorpora explícitamente las evidencias elegidas al repo.
