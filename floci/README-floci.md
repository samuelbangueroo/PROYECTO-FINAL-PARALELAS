# Clúster EKS local con Floci

Floci 2.5.0 emula EKS y arranca un nodo K3s en Docker. La entrega se puede reproducir desde PowerShell con los scripts versionados en esta carpeta. [API de EKS en Floci](https://github.com/floci-io/floci/blob/2.5.0/docs/services/eks.md#examples)

## 1. Arrancar y verificar con un comando

Con Docker Desktop abierto y el motor de contenedores Linux activo, ejecuta este comando desde la raíz del repositorio.

```powershell
.\floci\iniciar.ps1
```

El script usa el clúster `voltrix-final`, la imagen de GHCR etiquetada con el SHA actual de `origin/main` y el Inventario publicado del Equipo 1. Arranca todo el despliegue local y termina con `OK` si pasa la prueba funcional. La ejecución completa requiere acceso a GitHub, GHCR y al servidor de Inventario.

## 2. Qué prepara el script

`iniciar.ps1` levanta Floci con Compose en `127.0.0.1:4566`. Al crear el clúster por primera vez, crea o reutiliza su rol en IAM local. El rol se crea con una política de confianza que permite a EKS asumirlo. El script espera el estado `ACTIVE` y verifica con `kubectl` que el nodo esté `Ready`.

Después llama a `desplegar.ps1` para preparar el namespace `voltrix`, el `Secret` de la base de datos y el `ConfigMap` de Inventario. Aplica el volumen y el despliegue de PostgreSQL, ejecuta las migraciones con un `Job` y levanta el Deployment y el Service de Telemetría. Por último ejecuta `probar.ps1`.

Si repites el comando, reutiliza el clúster registrado, el volumen de PostgreSQL y el `Secret`. Usa `-Cluster otro-nombre` para una prueba con un clúster y una base nuevos.

## 3. Cambiar el número de réplicas

El valor predeterminado es dos. Este comando despliega y verifica tres réplicas de **Telemetría**.

```powershell
.\floci\iniciar.ps1 -Replicas 3
```

Vuelve a ejecutar `iniciar.ps1` con `-Replicas 2` o con los valores predeterminados para regresar a dos. Dos es el mínimo. Cada réplica tiene un límite de memoria de 256 MiB y `MAX_WORKERS=2`. Los pods atienden peticiones y los workers reparten cada lote dentro de la instancia que lo recibe. Las réplicas comparten PostgreSQL en el mismo nodo.

## 4. Elegir otra imagen o URL

Usa `-Imagen` para fijar una etiqueta o un digest. Si GitHub Actions todavía publica la imagen del último commit, espera a que termine o indica una etiqueta publicada. Si la imagen la construiste en Docker local, incluye `-ImportarImagen` para cargarla en K3s.

```powershell
.\floci\iniciar.ps1 -Imagen 'telemetria-api:prueba' -ImportarImagen
```

Usa `-InventarioUrl` para cambiar el proveedor. Si ese entorno usa otros activos, despliega con `-OmitirPrueba` y ejecuta `probar.ps1` con los IDs de ese catálogo, como se describe en el paso 6.

## 5. Crear solo el clúster

```powershell
.\floci\iniciar.ps1 -SoloCluster
```

Este modo termina después de comprobar `ACTIVE` y `Ready`. La [evidencia del primer avance](evidencia.txt) conserva una ejecución anterior con el clúster `voltrix-eks`.

## 6. Sprint 2 · Dos réplicas de Telemetría con Inventario

La prueba se ejecuta al final del comando principal. Este comando guarda la salida del despliegue y de la prueba en un archivo nuevo.

```powershell
.\floci\iniciar.ps1 | Tee-Object -FilePath "floci-$(Get-Date -Format yyyyMMdd-HHmmss).txt"
```

La prueba debe terminar en `OK`. Lee el número configurado en el Deployment, comprueba que todos sus pods estén listos en el Service y revisa `/health` en cada uno y a través del Service. Después consulta Inventario desde un pod y ejecuta los modos secuencial y paralelo en dos pods distintos. Cada modo procesa dos lecturas y descarta las otras dos. El otro pod recupera las lecturas válidas de cada lote, lo que comprueba que comparten los datos.

La prueba consulta Inventario con dos activos de la planta, uno de otra planta y un ID desconocido. Por defecto usa `PL-001-BB-01` y `PL-001-PS-01` como activos válidos. Para volver a probar un despliegue, ejecuta `.\floci\probar.ps1 -Contenedor floci-aws-eks-voltrix-final`. Si cambia el catálogo, ajusta `-Planta`, `-ActivoValido`, `-SegundoActivoValido`, `-ActivoOtraPlanta` y `-ActivoDesconocido`. Los lotes omiten `estadoReportado` y cada uno usa una métrica única para localizar sus lecturas.

La [evidencia del Avance 2](evidencia-sprint2.txt) documenta la prueba con dos réplicas. Para la entrega final guarda la salida con el SHA de la imagen usada. Los tiempos de esta prueba corresponden a lotes pequeños. La [comparación de rendimiento del equipo](../benchmarks/evidencias/benchmark-30000/README.md) utiliza lotes mayores.

## 7. Diagnosticar y repetir desde cero

```powershell
$nodo = 'floci-aws-eks-voltrix-final'
docker compose -f .\floci\compose.yml logs --tail 80 floci
docker exec $nodo kubectl -n voltrix get pods,job,pvc
docker exec $nodo kubectl -n voltrix get events --sort-by=.lastTimestamp
docker exec $nodo kubectl -n voltrix logs -l app=telemetria --prefix=true --tail=40
```

Si aparece `ImagePullBackOff`, comprueba la etiqueta de la imagen y que el nodo pueda acceder al registro. Si falla Inventario, revisa la URL y la respuesta HTTP que muestra la prueba.

Si Docker conserva el contenedor de un clúster cuyo registro se perdió al reiniciar Floci, usa un nombre nuevo con `-Cluster`. Eso también permite repetir la creación completa con una base vacía y conservar el entorno anterior.
