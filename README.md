# PROYECTO-FINAL-PARALELAS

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
Inventario pueden haberse conservado. El modo ejecutado sigue siendo secuencial.

Ejecuta las pruebas de integración con un Inventario simulado y sin una base
de datos externa con `uv run python -m unittest discover -s tests`.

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
