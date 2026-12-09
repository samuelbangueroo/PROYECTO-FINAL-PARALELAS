# Guion de sustentación · 15 minutos

12 diapositivas, 13 min 30 s de exposición y 90 s para demostración o preguntas. La tabla y la gráfica usan los datos seleccionados por el equipo en `benchmarks/evidencias/benchmark-final`.

## 01. Telemetría que conecta  las plantas  (00:00–00:30)

 Tiempo sugerido: 30 segundos.  Presentación de 13 minutos y medio, con 90 segundos para una demostración breve o preguntas. Apertura: “Somos el Equipo 2 y desarrollamos Telemetría de Plantas. Mostraremos cómo integramos el servicio, repartimos su carga y verificamos los resultados”. No leer todos los nombres en la portada.

## 02. Telemetría conecta los datos de las plantas (00:30–01:30)

 Tiempo sugerido: 60 segundos.  Explicar en un minuto el problema y el lugar del servicio. Telemetría recibe lotes, consulta Inventario para validar activos y guarda el histórico que consumen Alertas, Reportes y Pronóstico. Inventario conserva el estado vigente. Las flechas representan dependencias del diseño, no evidencia de llamadas efectivas de todos los consumidores. El crecimiento de 40 a 80 plantas pertenece al caso de negocio y no es el tamaño ensayado en el benchmark.

## 03. Tres capas y un contrato REST (01:30–02:45)

 Tiempo sugerido: 75 segundos.  El DAS propone separación de presentación, negocio y datos. Los routers reciben HTTP, los schemas validan, el servicio coordina y los adaptadores aíslan Inventario y PostgreSQL. Repository permite inyectar almacenamiento en las pruebas. Adapter encapsula el contrato externo. POST recibe lotes y devuelve conteos y métricas. GET consulta el histórico por planta con filtros y paginación. El contrato está en /openapi.yaml y Swagger en /docs. /health comprueba PostgreSQL. Evitar enumerar cada carpeta: explicar la responsabilidad y una ventaja concreta.

## 04. Cada activo completo va a una partición (02:45–04:00)

 Tiempo sugerido: 75 segundos.  Las lecturas de cada activo permanecen juntas. El particionador ordena grupos por cantidad de lecturas y asigna primero los más grandes al worker menos cargado. En el ejemplo: A tiene 6 lecturas, B 4, C 3 y D 2. Con tres particiones, D acompaña a C. Esto conserva la cronología de cada activo y evita coordinar sus lecturas entre procesos. No existe división de un mismo activo entre workers. El servicio filtra activos desconocidos o de otra planta antes de procesar. Después comunica cambios de estado a Inventario y guarda las lecturas válidas en una transacción local.

## 05. Un mismo cálculo, dos modos de ejecución (04:00–05:15)

 Tiempo sugerido: 75 segundos.  Ambos modos ejecutan procesar_particion: ordenar por fecha y posición de llegada, calcular cantidad, mínimo, máximo y media y detectar las primeras lecturas de cada racha de estado. Secuencial usa una partición; paralelo usa ProcessPoolExecutor persistente. Elegimos procesos para repartir trabajo de CPU en Python convencional y reutilizamos el pool. Los workers no tienen red ni ORM. El número efectivo respeta activos distintos y MAX_WORKERS, cuyo valor por defecto es 2. La equivalencia se comprueba por contenido y efectos, no solo por conteos. El envío efectivo de estados usa las lecturas válidas y el estado actual de Inventario; no consume los resúmenes de los workers.

## 06. Medimos la petición completa en local (05:15–06:15)

 Tiempo sugerido: 60 segundos.  Se midieron 100, 1.000, 5.000, 25.000 y 30.000 lecturas. Cada configuración tuvo un calentamiento excluido y cinco rondas, con orden alternado: 75 muestras medidas. Los valores son sintéticos con semilla 2026 sobre ocho activos verificados en Inventario, sin estadoReportado. La API y PostgreSQL corren localmente e Inventario es remoto. Equipo: Windows 11, Intel Core i3-2100, 2 núcleos físicos, 4 hilos lógicos y 6,89 GiB de RAM. API Docker Linux con 512 MiB y MAX_WORKERS=4, base con 256 MiB. El tiempo total incluye envío, validación, Inventario, procesamiento y persistencia. Las pruebas del cliente no son mediciones de rendimiento.

## 07. Resultados del tiempo total de ingesta (06:15–07:30)

 Tiempo sugerido: 75 segundos.  Esta tabla reproduce los datos seleccionados por el equipo, incluidos 4.005,91 / 4.496,93 / 3.873,09 ms para 25.000 lecturas. Con 100 gana paralelo/2; en los otros cuatro tamaños gana paralelo/4. No leer las 15 celdas: mostrar el patrón y dos ejemplos. En 1.000, paralelo/4 baja de 900,95 a 586,47 ms. En 25.000 baja de 4.005,91 a 3.873,09 ms. Los datos proceden de varias sesiones documentadas y las diferencias incluyen variación del proveedor y del equipo.

## 08. Cuatro workers ganan en cuatro tamaños (07:30–08:30)

 Tiempo sugerido: 60 segundos.  La gráfica usa exactamente las medianas de la tabla, con categorías de tamaño espaciadas por igual como la figura entregada. Los porcentajes comparan la mediana secuencial con paralelo/4: 3,32% menos para 25.000 y 3,24% menos para 30.000. Speedup es T secuencial / T paralelo: aproximadamente 1,034 en ambos casos. Dos workers pueden ser más lentos que secuencial. La existencia de cuatro hilos lógicos no implica cuatro núcleos físicos. El total incluye partes que permanecen secuenciales y un proveedor remoto, por lo que no se atribuye toda la diferencia al trabajo de los workers.

## 09. Docker y Terraform reproducen el despliegue (08:30–10:15)

 Tiempo sugerido: 105 segundos.  Docker construye la aplicación. Compose ejecuta API y PostgreSQL con límites de 256 MiB, reinicio y un volumen para datos. Solo API publica 8080; PostgreSQL escucha internamente en db:5433. El contenedor temporal Alembic aplica migraciones antes de arrancar la API. Terraform define VPC, subred, rutas, Security Group, rol SSM y EC2 de 1 GiB, con disco cifrado e IMDSv2. El bootstrap instala Docker, habilita 1 GiB de swap y ejecuta el despliegue. SSH está cerrado por defecto. El CD usa OIDC y SSM para actualizar la imagen. Las pruebas simuladas de Terraform validan el diseño pero no equivalen a ejecutar apply en AWS. Mostrar memoria, swap y salud de la instancia en la demo.

## 10. Dos réplicas comparten el histórico (10:15–11:45)

 Tiempo sugerido: 90 segundos.  La evidencia del 3 de diciembre registra dos pods Running, Deployment 2/2 y PVC Bound de 1 GiB. Las lecturas escritas desde un pod se recuperan desde el otro, porque comparten PostgreSQL. Cada pod tiene readinessProbe a /health y tope de memoria. Se consultó Inventario y se enviaron lotes en ambos modos: cuatro lecturas recibidas, dos procesadas y dos descartadas. Diferenciar pods de workers: cada réplica de API administra su propio pool. Para acreditar consumo real contra la versión final del proveedor, mostrar el log de Inventario que identifica equipo-2 y el directorio compartido con las URLs vigentes.

## 11. Las pruebas respaldan las decisiones (11:45–13:00)

 Tiempo sugerido: 75 segundos.  La suite del checkout entregado pasó 80 pruebas y 12 subtests. Incluye equivalencia secuencial/paralela con procesos reales, reparto sin pérdida, fechas extremas, concurrencia, errores HTTP y paginación. Dos reglas de import-linter comprueban capas y pureza del módulo de workers. Los tests HTTP e Inventario usan dobles y el rollback se prueba con SQLite; las evidencias de despliegue completan esa comprobación. En Windows los tests usan spawn porque forkserver es de Linux. /health comprueba solo PostgreSQL y queda fuera del límite de admisión. Las actualizaciones a Inventario preceden el guardado local, por lo que no hay transacción distribuida. No afirmar que la CI actual ejecuta pytest: el workflow de PR construye la imagen.

## 12. Una solución que podemos demostrar (13:00–13:30)

 Tiempo sugerido: 30 segundos.  Cerrar en 30 segundos. Los autores del DAS son Juan Diego Cárdenas Mejía, Samuel Banguero Ortega, Juan José Rodríguez Lozano, Valeria Zamudio Arevalo y Luis Santiago Arenas Hincapié. Cada integrante debe poder explicar su contribución con un commit, PR o evidencia real. Los hitos del curso fueron diseño el 19/11, Avance 1 el 26/11, Avance 2 el 03/12 y entrega final el 10/12; las fechas no prueban puntualidad por sí mismas. Reservar 90 segundos para /health, un lote pequeño, su consulta, los dos pods y el log del proveedor. Si la demostración no corresponde a la versión en vivo, identificarla como evidencia histórica.

## Demo breve / 13:30–15:00

Mostrar /health, enviar un lote pequeño y consultar el histórico. Mostrar dos pods listos y el registro del consumidor equipo-2 en Inventario. Llevar a mano memoria, swap, URLs del directorio compartido y los registros de entregas y aportes individuales. Evitar ejecutar el benchmark completo durante los 15 minutos.

## Preguntas de respaldo

- ¿Por qué procesos? Reparten trabajo de CPU fuera del GIL de Python convencional.
- ¿Más workers siempre ayudan? No, existen transporte y etapas secuenciales.
- ¿Un pod equivale a un worker? No, cada réplica administra su propio pool.
- ¿/health prueba Inventario? No, solo PostgreSQL.
- ¿El rollback revierte Inventario? No, es una transacción local.
- ¿Los valores son de sensores reales? No, son sintéticos sobre activos verificados.
