# PROYECTO-FINAL-PARALELAS

## Benchmark local · Avance 2

El paquete [benchmarks](benchmarks/README.md) compara la ingesta secuencial y paralela
con datos generados o lecturas importadas desde JSON. Valida los activos distintos,
los workers efectivos y los descartes; distingue tiempo HTTP y procesamiento.
La medición completa requiere Inventario operativo y PostgreSQL local.

## API de Telemetría · Avance 1

Desde la raíz del repositorio, copia `.env.example` a `.env` si aún no existe y ejecuta
`docker compose up --build`. Si ya tienes un `.env`, añade o actualiza
`INVENTARIO_URL=http://inventario-voltrix.duckdns.org:7060`.
Compose inicia PostgreSQL, aplica las migraciones y expone la API en el puerto 8080.

El contrato se sirve en `/openapi.yaml` y Swagger UI está en `/docs`.

```bash
curl -i http://localhost:8080/health
curl -i -X POST http://localhost:8080/telemetria \
  -H 'Content-Type: application/json' \
  -d '{"lecturas":[
    {"plantaId":"PL-001","activoId":"PL-001-PS-07","fechaHora":"2026-11-19T15:30:00Z","metrica":"potencia","valor":250,"unidad":"W"},
    {"plantaId":"PL-001","activoId":"PL-002-TB-01","fechaHora":"2026-11-19T15:30:00Z","metrica":"potencia","valor":250,"unidad":"W"},
    {"plantaId":"PL-001","activoId":"PL-999-PS-01","fechaHora":"2026-11-19T15:30:00Z","metrica":"potencia","valor":250,"unidad":"W"}
  ]}'
curl -i 'http://localhost:8080/telemetria/PL-001?desde=2026-11-19T00:00:00Z&metrica=potencia&limit=10'
```

El Inventario del primer avance está en modo demo. Su consulta por lotes
acepta el cuerpo de ejemplo de su OpenAPI. El lote anterior envía esos
tres IDs y debe devolver una lectura procesada y dos descartadas, una
por planta incorrecta y otra por activo desconocido. Para procesar lotes
arbitrarios se necesita que el Equipo 1 habilite la consulta general.

La ingesta consulta Inventario para validar los activos y sus plantas.
Persiste las lecturas válidas en PostgreSQL, reporta los descartes y, si
hay estados reportados, envía a Inventario los cambios en orden cronológico.
Las actualizaciones de Inventario se solicitan antes de guardar el lote local.
Si Inventario falla, la API devuelve `502`; los cambios ya aplicados en
Inventario pueden haberse conservado.

### Procesamiento secuencial y paralelo (Avance 3)

`POST /telemetria?modo=secuencial|paralelo&workers=1..64` (por defecto `paralelo`).
Las lecturas válidas se agrupan por activo y se reparten en particiones
equilibradas por cantidad de lecturas (`app/services/procesamiento.py`). Cada
partición se procesa con la misma función pura: ordena por `fechaHora`, colapsa
las rachas de `estadoReportado` y calcula estadísticas de `valor`. En modo
secuencial se procesa una sola partición en el hilo de la petición; en modo
paralelo, un `ProcessPoolExecutor` persistente. Solo el hilo principal guarda,
en una transacción.

- `workers` efectivo = `min(workers pedidos, activos válidos, MAX_WORKERS)`.
  Si no se envía, se usa `min(CPUs, MAX_WORKERS)`. En secuencial siempre es 1.
- `MAX_WORKERS` (variable de entorno) vale 2 por defecto, por el límite de 256 MiB del contenedor.
- `duracionMs` mide solo particionar, procesar y reunir. No incluye leer la
  petición, Inventario ni el guardado. `elementos` son las lecturas válidas procesadas.

El modo paralelo prepara los grupos en una sola pasada y transporta las fechas UTC
como claves binarias cronológicas; otras zonas fijas usan enteros de microsegundos.
Esto evita serializar un objeto de zona horaria por lectura. Los workers ejecutan la misma función de estadísticas y
cambios que la versión secuencial. Las fechas de los cambios se restituyen desde
las lecturas originales, conservando su zona y precisión. Para fechas sin zona
o con zonas dependientes de la fecha se conserva el transporte original.
El tiempo de preparación y transporte sigue incluido en `duracionMs`.
La [comparación antes/después](benchmarks/evidencias/optimizacion-paralelo/README.md)
conserva las mediciones de esta optimización y sus límites.

Pruebas y reglas de capas (dependencias de desarrollo):

```bash
uv run pytest
uv run lint-imports
```

### Integración con PostgreSQL

La presentación está en `app/routers` y `app/schemas`, y el servicio que
coordina la ingesta y la consulta está en `app/services`.

La aplicación usa PostgreSQL por defecto. Para pruebas se puede pasar otro
`RepositorioTelemetria` a `crear_app(repositorio)`. La interfaz define tres
operaciones:

- `guardar(lecturas)` persiste el lote completo en una transacción.
- `consultar(filtros, offset=..., limite=...)` aplica los filtros y ordena
  por fecha e ID interno antes de paginar. La API pide hasta 201 filas
  para detectar si hay otra página y devuelve como máximo 200.
- `disponible()` comprueba rápidamente la conexión que usa el repositorio.
  Los fallos de almacenamiento se traducen a `RepositorioNoDisponible`
  para que la API devuelva el `503` del contrato.
