# Verificación de la entrega

Fecha: 9 de diciembre de 2026, Colombia.

## Pruebas de la aplicación y del cliente de benchmark

Código de aplicación: `main`, commit `b6509e446b8bd21f2bbab4d224bd54170d68afdb`.
Se añadieron `tests/test_contrato_http.py` y `tests/conftest.py`. No se modificó
el código de producción, los cálculos de métricas ni los resultados históricos.

Resultado en el checkout de publicación: **80 pruebas correctas y 12 subtests correctos** en 17,47 s.
Dos advertencias de dependencias: deprecación de OpenTelemetry y del uso de httpx
con el TestClient de Starlette. No son fallos de las pruebas.

Comando equivalente del proyecto:

```bash
uv run python -m pytest tests benchmarks/tests -q
```

En este equipo se usó Python 3.14 en Windows y dependencias en una carpeta temporal.
Se respetaron las versiones fijadas de FastAPI 0.162.0 y Pydantic 2.14.1. Para
dependencias con rangos abiertos se instalaron versiones que cumplen pyproject.toml,
sin modificar uv.lock. No se ejecutó con un entorno sincronizado desde el lockfile.
`tests/conftest.py` adapta solo pytest para usar procesos reales `spawn` en Windows,
donde no está disponible `forkserver`. No es una prueba del arranque Linux de producción.

El contrato HTTP se prueba con dobles de dependencias. La atomicidad se prueba
con SQLite. No se ejecutaron nuevas llamadas a Inventario, escrituras en EC2,
benchmarks reales ni despliegues.

## Reglas de arquitectura

Import-linter: **2 contratos conservados, 0 rotos**, 42 archivos analizados.
Se verifica la separación de capas y que los workers no importen ORM, red o frameworks.

```bash
uv run lint-imports
```

## Diapositivas HTML

Revisión en Microsoft Edge sin interfaz visible y capturas de las 12 diapositivas.
Se inspeccionaron visualmente todas mediante una hoja de contacto.

Guion de 13 min 30 s de exposición, con 90 s para demostración o preguntas.

- Sin errores JavaScript ni desbordamientos detectados en el contenido.
- Navegación por teclado, índice, notas y anclaje por URL comprobados.
- Las 15 medianas de tabla y gráfica coinciden con las imágenes seleccionadas por
  el usuario y con `benchmarks/evidencias/benchmark-final/resumen.csv`.
- Tabla HTML y gráfica SVG editables. Imágenes originales conservadas en `assets/`.
- Tres capturas de integración conservadas sin alterar sus píxeles, con selector
  y ampliación comprobados en la diapositiva 10, también sin conexión.
- Funcionamiento sin conexión y sin descargas de librerías, fuentes o imágenes.
- Vista comprobada a 1440×900, 1366×768, 1920×1080 y 390×844.
- Impresión de todas las diapositivas, incluso las que están ocultas al presentar,
  con 12 páginas comprobadas en la exportación de prueba.
- Soporte de reducción de movimiento según la preferencia del sistema.

Las evidencias de infraestructura incluidas en las diapositivas son históricas.
La matriz de FUENTES.md y las notas señalan las comprobaciones adicionales que
requiere la rúbrica, especialmente la ejecución real de Terraform y swap. Las capturas de integración aportadas por el usuario se incorporan en la diapositiva 10.
