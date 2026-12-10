# Fuentes y cobertura de la rúbrica

La presentación usa el código del proyecto y los resultados de `benchmarks/evidencias/benchmark-final/resumen.csv`, seleccionados por el usuario mediante la tabla y la gráfica adjuntas. Las 15 medianas coinciden con esas imágenes, incluidos los valores de 25.000 lecturas: 4.005,91 / 4.496,93 / 3.873,09 ms. No se modificaron los valores medidos. Las etiquetas de sesión y las referencias de los metadatos se normalizaron.

La tabla es HTML y la gráfica es SVG, ambas editables y basadas en el mismo CSV. Se conservan las imágenes entregadas en `assets/` como referencia. Las capturas de integración están incrustadas en el HTML para funcionar sin conexión.

## Cobertura y tiempos

| Criterio | Peso | Diapositivas | Respaldo |
|---|---:|---|---|
| RA1: paralelismo | 30% | 4–8, 11 | Descomposición, equivalencia, muestras, tabla y gráfica |
| RA2: arquitectura y consumo | 20% | 2–3, 10, 12 | DAS, OpenAPI, cliente, evidencia HTTP y entregas |
| RA3: despliegue e IaC | 35% | 9–10 | Docker, Compose, Terraform, CD y Floci |
| Comunicación individual | 10% | Todas | Guion de 13:30, más 1:30 de demo o preguntas |
| Equipo | 5% | 12 | Autores del DAS y aportes individuales con registros |

RA2 asigna 12% a arquitectura y consumo, y 8% a entregas: diseño 2%, Avance 1 3%, Avance 2 3%.

## Fuentes proporcionadas

- `4_Resumen_Proyecto_Voltrix_Energy (1).pdf`, pp. 3–4: lineamientos y rúbrica.
- `3_Caso_Estudio_Voltrix_Necesidades (1).pdf`: descomposición de datos.
- `1_Caso_Estudio_Voltrix_Contexto (1).pdf`: escenario de 40 a 80 plantas.
- `das.txt`: autores, capas, atributos de calidad y vistas.
- `benchmarks/evidencias/benchmark-final`: CSV, muestras, método y figuras.
- `app/services/procesamiento.py`, `app/services/telemetria.py`, `openapi.yaml`: implementación y contrato.
- `infra/terraform`, `.github/workflows`, `docker-compose.yml`, `floci`: infraestructura y despliegue.
- `tests` y `benchmarks/tests`: verificación automatizada.

Las pruebas simuladas de Terraform no demuestran un arranque real en AWS. La evidencia de Floci es del 3 de diciembre. La diapositiva 10 incorpora tres capturas del proveedor y de Telemetría, detalladas en [EVIDENCIAS-INTEGRACION.md](EVIDENCIAS-INTEGRACION.md). Para la demo final quedan el directorio compartido actualizado, memoria y swap de EC2 y los aportes reales de cada integrante. Estas aclaraciones quedan en las notas para mantener concisa la exposición.
