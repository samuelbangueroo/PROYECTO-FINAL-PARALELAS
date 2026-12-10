# Voltrix Energy · Telemetría de Plantas

Servicio del **Equipo 2** para recibir lecturas de plantas, validarlas contra
Inventario de Activos y conservar su histórico en PostgreSQL. Expone una API REST
para Alertas, Reportes y Pronóstico. Implementa una línea base secuencial y
descomposición de datos por activo con un pool persistente de procesos.

## Sustentación final · 10 de diciembre de 2026

Abrir [las diapositivas HTML](docs/sustentacion/index.html) en el navegador.
Son 12 diapositivas para 15 minutos. Funcionan sin conexión, sin dependencias y sin iniciar la API.

- **← / → o espacio:** navegar. **Inicio / Fin:** primera o última diapositiva.
- **F:** pantalla completa. **N:** notas. **O:** índice. **?:** ayuda.
- La tabla y la gráfica usan los resultados elegidos para la sustentación. **Ctrl + P** imprime todas las diapositivas.
- [Guion de exposición](docs/sustentacion/GUION.md).
- [Fuentes, cobertura de la rúbrica y evidencias pendientes](docs/sustentacion/FUENTES.md).
- [Capturas de integración con Inventario y los equipos 4 y 5](docs/sustentacion/EVIDENCIAS-INTEGRACION.md).
- [Verificaciones de esta entrega](docs/sustentacion/VERIFICACION.md).

La presentación usa el código del proyecto y los resultados de
`benchmarks/evidencias/benchmark-final`, seleccionados por el equipo. Esta entrega
añade documentación y pruebas sin modificar la aplicación ni las mediciones.

## Inicio rápido

Requiere Docker con **contenedores Linux**, Docker Compose y acceso a Inventario.
Para desarrollar y probar se necesita Python >=3.13 y uv. La API paralela usa
`forkserver`, disponible en Linux.

Desde la raíz, copiar `.env.example` a `.env` **solo si no existe**, cambiar la
contraseña y comprobar `INVENTARIO_URL`. No publicar `.env`.

```powershell
Copy-Item .env.example .env   # Solo en la primera configuración
docker compose up -d --build
docker compose ps
curl.exe --fail http://localhost:8080/health
```

Compose inicia PostgreSQL, aplica `alembic upgrade head` y expone la API en **8080**.
PostgreSQL usa **5433** dentro de la red privada y no publica puertos.
El volumen `pgdata` conserva las lecturas entre reemplazos de contenedores.

| Variable | Uso |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Base y credenciales del Compose |
| `INVENTARIO_URL` | URL base del servicio del Equipo 1 |
| `DATABASE_URL` | Requerida por la aplicación; Compose la construye con el host `db` |
| `MAX_WORKERS` | Tope del pool, 2 por defecto. Compose base no transmite esta variable del host |

El ejemplo configura Inventario en `http://inventario-voltrix.duckdns.org:7060`.
Confirmar su URL vigente en el directorio compartido. Para cuatro workers locales,
usar el override de [benchmarks](benchmarks/README.md), que configura tope y memoria.

## API y contrato

| Operación | Propósito |
|---|---|
| `POST /telemetria?modo=secuencial\|paralelo&workers=1..64` | Ingesta y métricas del modo ejecutado |
| `GET /telemetria/{plantaId}` | Histórico filtrado y paginado |
| `GET /health` | Disponibilidad de PostgreSQL |
| `GET /openapi.yaml` | Contrato publicado |
| `GET /docs` | Swagger UI |

El modo por defecto es `paralelo`. Cada lectura requiere `plantaId`, `activoId`,
`fechaHora` RFC 3339 con zona horaria, `metrica`, `valor` numérico finito y `unidad`.
`estadoReportado` es opcional, pero debe contener un estado válido si aparece.
Los esquemas rechazan campos adicionales.

`GET /health` incluye `version: "1.0.0"` tanto en la respuesta saludable como
cuando PostgreSQL no está disponible. El campo identifica la versión de la API,
no el SHA del commit ni la versión del contrato OpenAPI.

La consulta admite `desde` inclusivo, `hasta` exclusivo, `activoId`, `tipoActivo`,
`metrica`, `limit` (1–200, por defecto 50) y `offset` (>=0, por defecto 0).
`X-Next-Offset` indica otra página. El repositorio ordena por fecha e ID interno
antes de paginar y pide una fila adicional para detectar si hay más resultados.

Guardar este cuerpo como `lote.json`. Revalidar los IDs si cambia el catálogo:

```json
{
  "lecturas": [
    {"plantaId":"PL-001","activoId":"PL-001-PS-01","fechaHora":"2026-11-19T15:30:00Z","metrica":"potencia","valor":250,"unidad":"W"},
    {"plantaId":"PL-001","activoId":"PL-002-TB-01","fechaHora":"2026-11-19T15:30:00Z","metrica":"potencia","valor":250,"unidad":"W"},
    {"plantaId":"PL-001","activoId":"PL-999-PS-01","fechaHora":"2026-11-19T15:30:00Z","metrica":"potencia","valor":250,"unidad":"W"}
  ]
}
```

```powershell
curl.exe -i -X POST "http://localhost:8080/telemetria?modo=secuencial&workers=1" -H "Content-Type: application/json" --data-binary "@lote.json"
curl.exe -i "http://localhost:8080/telemetria/PL-001?metrica=potencia&limit=10"
```

Con ese catálogo se espera una lectura procesada y dos descartadas, por planta
incorrecta y activo desconocido. La respuesta incluye conteos, activos inválidos
cuando corresponde y métricas del modo realmente ejecutado.

## Arquitectura y procesamiento

| Carpeta | Responsabilidad |
|---|---|
| `app/routers`, `app/schemas` | HTTP y contrato de entrada y salida |
| `app/services` | Coordinación de ingesta, consultas y procesamiento |
| `app/clients` | Adaptador HTTP de Inventario |
| `app/repositories`, `app/models` | Persistencia mediante SQLAlchemy |
| `app/core` | Configuración, conexión y tipos compartidos |

La ingesta consulta Inventario, filtra, procesa, comunica cambios de estado y guarda
el lote local. Inventario mantiene el estado vigente y Telemetría el histórico.

`Particionador` agrupa por activo y asigna grupos de mayor a menor a la partición
menos cargada (LPT). **Un activo nunca se divide**. `procesar_particion` ordena
cronológicamente, colapsa rachas y calcula cantidad, mínimo, máximo y media.
Secuencial usa una partición; paralelo usa `ProcessPoolExecutor` persistente.
Los workers no acceden a red, base ni ORM. Las fechas compactas conservan orden,
zona y microsegundos. La [comparación de optimización](benchmarks/evidencias/optimizacion-paralelo/README.md)
documenta ese cambio previo y sus límites.

- Workers efectivos: `min(pedidos, activos válidos distintos, MAX_WORKERS)`.
  Sin `workers` se parte de las CPU disponibles y se aplica el tope.
  Secuencial reporta 1. Sin lecturas válidas no se lanza el pool.
- `elementos` cuenta lecturas válidas. `duracionMs` conserva su significado actual:
  preparar, particionar, procesar y reunir. El benchmark HTTP mide la petición completa.
- El proceso principal guarda las lecturas en una transacción local. Los resúmenes
  no se guardan como agregados ni se devuelven en el POST. El envío de estados se
  calcula desde las lecturas válidas contrastando fecha y estado con Inventario.
- Se puede inyectar otro `RepositorioTelemetria` con `crear_app(repositorio)`.
  Su interfaz define `guardar`, `consultar` y `disponible`.

## Pruebas y reglas de dependencias

```bash
uv sync --group dev
uv run python -m pytest tests benchmarks/tests -q
uv run lint-imports
```

Se incluye `benchmarks/tests` expresamente: el `testpaths` actual solo descubre
`tests` por defecto. Se comprueban equivalencia, reparto, fechas, concurrencia,
rollback, activos, estados, errores HTTP, salud y paginación. Import-linter verifica
las capas y la pureza del módulo de workers.

En Windows, `tests/conftest.py` cambia **solo durante pytest** el contexto solicitado
de `forkserver` a `spawn`, con procesos reales. Producción conserva su configuración
Linux. Los tests HTTP y de Inventario usan dobles, y el rollback usa SQLite.
No reemplazan una prueba con PostgreSQL real o el consumo entre equipos.

## Benchmark local

La [guía de benchmark](benchmarks/README.md) documenta preparación, ejecución y
auditoría de lotes equivalentes, generados o importados. Medir **localmente**, no
en EC2. Los tests del cliente simulan respuestas y no son evidencia de rendimiento.

La [comparación final](benchmarks/evidencias/benchmark-final/README.md)
conserva 75 muestras, cinco rondas por configuración y un calentamiento excluido.
Medianas del **tiempo total de la petición**, en milisegundos:

| Lecturas | Secuencial / 1 | Paralelo / 2 | Paralelo / 4 |
|---:|---:|---:|---:|
| 100 | 442,99 | 321,35 | 387,86 |
| 1.000 | 900,95 | 1.186,10 | 586,47 |
| 5.000 | 1.730,78 | 2.237,69 | 1.552,87 |
| 25.000 | 4.005,91 | 4.496,93 | 3.873,09 |
| 30.000 | 6.679,29 | 7.415,13 | 6.462,65 |

Con 30.000, paralelo/4 obtiene **1,034×** de aceleración y **3,24% menos tiempo**.
Con 25.000, paralelo/4 reduce el tiempo un **3,32%**. Cuatro workers obtienen
la menor mediana en cuatro de los cinco tamaños. Más workers no garantizan una mejora.

Entorno: Windows 11, Intel Core i3-2100, 2 núcleos físicos / 4 hilos lógicos,
6,89 GiB RAM. API Docker Linux con 512 MiB y `MAX_WORKERS=4`, PostgreSQL con
256 MiB, Inventario remoto y valores sintéticos sobre ocho activos existentes,
semilla 2026 y sin `estadoReportado`. Los resultados reúnen tres sesiones de medición; una se interrumpió por un 502
del proveedor. La variación de red y recursos
limita atribuir la diferencia al paralelismo. Los CSV y `metodo.json` conservan
su procedencia; esta entrega no cambia las mediciones.

También se conserva la [comparación histórica con 30.000](benchmarks/evidencias/benchmark-30000/README.md),
con su propia procedencia. No mezclar sesiones como si fueran una sola medición.

## Docker, EC2 y entrega continua

Compose define API, PostgreSQL y un contenedor temporal de migración. API y base
tienen límite de 256 MiB y reinicio `unless-stopped`; PostgreSQL configura buffers
de 32 MB y hasta 20 conexiones. Solo la API publica un puerto. En la instancia de
1 GiB se debe comprobar memoria y swap durante una prueba funcional de baja carga.

La CI de PR valida la construcción Docker. Al actualizar main,
[deploy.yml](.github/workflows/deploy.yml) publica en GHCR y despliega mediante OIDC
y AWS SSM. [deploy.sh](scripts/deploy.sh) aplica migraciones y comprueba salud.
La CI actual no ejecuta pytest automáticamente.

El módulo [infra/terraform](infra/terraform/README.md) crea una EC2 nueva con red,
Docker, swap y arranque automático. Incluye pruebas con un proveedor simulado y un
workflow de validación. Crear recursos reales requiere revisar el plan y ejecutar
`apply` por separado; esta publicación no modifica la instancia existente.

## Floci EKS y dos réplicas

La [guía de Floci](floci/README-floci.md#6-sprint-2--dos-réplicas-de-telemetría-con-inventario)
describe el clúster emulado con K3s. [desplegar.ps1](floci/desplegar.ps1) aplica
ConfigMap, Secret, PostgreSQL, PVC, migraciones y dos réplicas detrás de un Service.
Cada pod usa readinessProbe y límite de memoria. Los recursos están en
[floci/k8s](floci/k8s).

La [evidencia del 3 de diciembre](floci/evidencia-sprint2.txt) registra dos réplicas
listas, consulta a Inventario, ambos modos y lectura desde el otro pod.
Es evidencia histórica emulada y no acredita un EKS real ni la disponibilidad
actual de las versiones finales de los demás equipos.

## Operación y consumo entre equipos

| Código | Situación |
|---|---|
| `400 SOLICITUD_INVALIDA` | Datos o parámetros fuera del contrato |
| `429 SOBRECARGA` | Admisión llena, con `Retry-After: 1` |
| `502 DEPENDENCIA_FALLIDA` | Fallo o respuesta inválida de Inventario |
| `503 NO_DISPONIBLE` | Error de almacenamiento |

Las respuestas llevan `X-Request-Id`. Los logs JSON incluyen método, ruta,
consumidor, estado HTTP y duración. Las llamadas a Inventario incluyen
`X-Equipo-Consumidor: equipo-2`. El timeout por defecto es 5 segundos; el cliente
no implementa reintentos automáticos ni propaga el request ID de Telemetría.

`/health` comprueba **solo PostgreSQL**. Los cambios a Inventario ocurren antes de
guardar el lote: si un paso posterior falla, los cambios remotos aceptados pueden
permanecer. No hay una transacción distribuida.

Para acreditar consumo real final, mostrar el log del proveedor, hacer una prueba
pequeña desde EC2 y mantener el directorio compartido con URL base, OpenAPI, salud,
dependencias, fecha y contacto. El guion propone una demostración y señala las
evidencias adicionales requeridas por la rúbrica.
