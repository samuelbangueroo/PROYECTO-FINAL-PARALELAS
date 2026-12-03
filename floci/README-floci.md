# Clúster EKS local con Floci

Esta guía reproduce el punto 5 del proyecto Voltrix Energy. Floci crea un clúster EKS emulado en el equipo local y usa K3s para ejecutar Kubernetes. La prueba queda completa cuando Floci reporta el clúster `ACTIVE` y `kubectl` muestra un nodo `Ready`. [Floci EKS](https://github.com/floci-io/floci/blob/2.5.0/docs/services/eks.md#modes)

## 1. Preparar el entorno

Abre Docker Desktop con el motor de contenedores Linux activo. En el equipo de la demostración se usó Windows con WSL 2. Ejecuta los siguientes comandos en la misma sesión de PowerShell, desde la raíz del repositorio, donde está la carpeta `floci`.

```powershell
Set-Location 'C:\Users\HP\Desktop\proyectofinalinfra\PROYECTO-FINAL-PARALELAS'
docker info --format '{{.OSType}}'
docker compose version
```

Usa la ruta de tu clon si es diferente. El primer comando de Docker debe imprimir `linux`.

## 2. Iniciar Floci

```powershell
docker compose -f .\floci\compose.yml up -d
$floci = 'http://127.0.0.1:4566'
$cluster = 'voltrix-eks'
Invoke-RestMethod "$floci/_floci/health"
```

Si Floci todavía está arrancando, repite la última consulta. `compose.yml` fija la imagen de Floci en `2.5.0`, publica su API en el puerto local `4566` y le da acceso al motor de Docker para iniciar K3s. La variable `FLOCI_SERVICES_EKS_MOCK` está en `false` para levantar Kubernetes y poder consultarlo. [Configuración de Floci EKS](https://github.com/floci-io/floci/blob/2.5.0/docs/services/eks.md#modes)

## 3. Crear el clúster

Consulta primero qué clústeres tiene el emulador.

```powershell
(Invoke-RestMethod "$floci/clusters").clusters
```

Si `voltrix-eks` ya aparece, pasa a la verificación. Si la lista está vacía o el nombre no aparece, ejecuta este bloque una vez.

```powershell
$solicitud = @{
    name = $cluster
    roleArn = 'arn:aws:iam::000000000000:role/eks-role'
    resourcesVpcConfig = @{ subnetIds = @(); securityGroupIds = @() }
} | ConvertTo-Json

Invoke-RestMethod "$floci/clusters" -Method Post -ContentType 'application/json' -Body $solicitud
```

PowerShell envía la solicitud HTTP a Floci en `127.0.0.1`. El `roleArn` del ejemplo identifica un rol simulado. La solicitud se hace con PowerShell y el paso siguiente usa el `kubectl` incluido en el contenedor de K3s. [API de EKS en Floci](https://github.com/floci-io/floci/blob/2.5.0/docs/services/eks.md#examples)

## 4. Verificar y guardar la evidencia

Consulta el estado de Floci. Si todavía aparece `CREATING`, repite la consulta hasta ver `ACTIVE`. La primera creación puede tardar mientras Docker descarga la imagen de K3s.

```powershell
$estado = (Invoke-RestMethod "$floci/clusters/$cluster").cluster
$estado | Select-Object name, status, endpoint
```

Después consulta los nodos. `docker exec` ejecuta `kubectl` dentro del contenedor del clúster, de modo que la consulta llega al Kubernetes de esta demo. Busca `Ready` en la columna `STATUS`.

```powershell
docker exec floci-aws-eks-voltrix-eks kubectl get nodes -o wide
```

La evidencia incluida en `floci/evidencia.txt` muestra `voltrix-eks ACTIVE` en `https://localhost:6500` y un nodo `Ready` con rol `control-plane`. El puerto de Kubernetes se asigna al crear el clúster y puede variar si el `6500` está ocupado.

Una vez que veas ambos resultados, puedes actualizar `floci/evidencia.txt` con este bloque. Las dos salidas se guardan juntas en UTF-8.

```powershell
$estado = (Invoke-RestMethod "$floci/clusters/$cluster").cluster
if ($estado.status -ne 'ACTIVE') { throw "Estado del clúster: $($estado.status)" }

$nodos = docker exec floci-aws-eks-voltrix-eks kubectl get nodes -o wide
if ($LASTEXITCODE -ne 0 -or -not ($nodos | Select-String '\sReady\s')) {
    throw 'kubectl todavía no muestra un nodo Ready.'
}

$resumen = ($estado | Select-Object name, status, endpoint | Format-Table | Out-String).Trim()
@($resumen; ''; $nodos) | Set-Content -LiteralPath .\floci\evidencia.txt -Encoding utf8
Get-Content -LiteralPath .\floci\evidencia.txt
```

Si Floci no responde o el clúster aparece en `FAILED`, revisa los registros.

```powershell
docker compose -f .\floci\compose.yml logs --tail 80 floci
docker ps -a --filter 'name=floci-aws-eks-voltrix-eks'
```

## 5. Repetir la prueba desde cero

Cuando quieras repetir la prueba, hazlo desde la misma carpeta con Floci todavía en ejecución. Conserva `compose.yml`, este README y la evidencia. Puedes respaldar `evidencia.txt` en la carpeta superior antes de regenerarla. El `DELETE` elimina el clúster local y las cargas que hayas desplegado dentro de él. [Operación DeleteCluster](https://github.com/floci-io/floci/blob/2.5.0/docs/services/eks.md#supported-operations)

*OJO VIVO! si usted sigue en la misma TERMINAL los dos primeros comandos ($floci, $cluster) SOBRAN*
*Si les ejecuta tampoco se daña nada, pero puede ahorrar tiempo!!!*

```powershell
$floci = 'http://127.0.0.1:4566'
$cluster = 'voltrix-eks'
Invoke-RestMethod "$floci/clusters/$cluster" -Method Delete
(Invoke-RestMethod "$floci/clusters").clusters
```

Cuando `voltrix-eks` ya no aparezca en la lista, baja el proyecto Compose de Floci.

```powershell
docker compose -f .\floci\compose.yml down
```

Vuelve al paso 2 y sigue hasta obtener `ACTIVE` y `Ready` otra vez. Puedes reutilizar las imágenes descargadas para acelerar el ensayo. El despliegue de Telemetría en EC2 se administra aparte.

## 6. Sprint 2 · Dos réplicas de Telemetría con Inventario

En esta prueba intervienen dos APIs. **Telemetría** corre con dos pods en el clúster local de Floci y ambos usan el mismo **PostgreSQL local**. Telemetría llama por HTTP a **Inventario de Activos** (Equipo 1) para comprobar los activos del lote. PostgreSQL es el almacenamiento. Los demás servicios del proyecto quedan fuera de esta prueba.

Para probar con el proveedor real usamos la URL de Inventario que publicó el Equipo 1. Con esa URL necesitas conexión a su servidor desde los pods. Para un ensayo completamente local, levanta la API de Inventario según las instrucciones de su equipo y pasa una URL accesible desde los pods, por ejemplo el DNS de su `Service` si está desplegada en el clúster. Usa los IDs de prueba que existan en ese entorno. Dentro de un pod, `localhost` apunta al propio pod.

### 6.1. Iniciar el clúster de la prueba

Abre Docker Desktop con contenedores Linux y ejecuta lo siguiente desde la raíz del repo en PowerShell. La validación final usa `voltrix-sprint2-final`. Si ya tienes otro clúster local en `ACTIVE` con un nodo `Ready`, puedes usar su nombre en `$cluster` y conservar su base de datos.

```powershell
docker compose -f .\floci\compose.yml up -d --wait
$floci = 'http://127.0.0.1:4566'
$cluster = 'voltrix-sprint2-final'
Invoke-RestMethod "$floci/_floci/health"

if ($cluster -notin (Invoke-RestMethod "$floci/clusters").clusters) {
    $solicitud = @{
        name = $cluster
        roleArn = 'arn:aws:iam::000000000000:role/eks-role'
        resourcesVpcConfig = @{ subnetIds = @(); securityGroupIds = @() }
    } | ConvertTo-Json
    Invoke-RestMethod "$floci/clusters" -Method Post -ContentType 'application/json' -Body $solicitud
}
```

Cuando Floci reporte `ACTIVE`, espera a que el nodo esté `Ready`. El manifiesto reserva un volumen local en el único nodo de esta demo.

```powershell
(Invoke-RestMethod "$floci/clusters/$cluster").cluster | Select-Object name, status, endpoint
$nodo = "floci-aws-eks-$cluster"
docker exec $nodo kubectl wait --for=condition=Ready nodes --all --timeout=120s
```

Si tras reiniciar Docker Floci pierde el registro y queda un contenedor detenido con ese nombre, elige otro nombre en `$cluster` y vuelve a crear el clúster. Pasa el valor actualizado de `$nodo` a los dos scripts. El clúster nuevo empieza con una base vacía.

### 6.2. Construir y desplegar Telemetría

El commit de referencia es [`40b8c77` de `main`](https://github.com/samuelbangueroo/PROYECTO-FINAL-PARALELAS/commit/40b8c776ba02ccb6aca7ddc14354807962cbf5de). Incorpora el cliente de Inventario y ambos modos de procesamiento. Construir desde su SHA permite repetir esta prueba sin cambiar la rama activa de tu copia.

```powershell
$commit = '40b8c776ba02ccb6aca7ddc14354807962cbf5de'
$imagen = "docker.io/library/telemetria-api:${commit}"
docker build -t $imagen "https://github.com/samuelbangueroo/PROYECTO-FINAL-PARALELAS.git#$commit"
if ($LASTEXITCODE -ne 0) { throw 'Fallo la construccion de Telemetria.' }

$inventario = 'http://inventario-voltrix.duckdns.org:7060'
.\floci\desplegar.ps1 -Contenedor $nodo -Imagen $imagen -InventarioUrl $inventario -ImportarImagen
```

`-ImportarImagen` carga en el `containerd` de K3s la imagen que acabas de construir en Docker Desktop. Si la imagen ya está publicada en un registro al que K3s puede acceder, pasa su referencia completa en `-Imagen` y omite ese parámetro. Usa una etiqueta por commit para identificar la versión.

El script crea el namespace `voltrix` y un `Secret` local con las credenciales de la base. Carga `INVENTARIO_URL` en el `ConfigMap`, inicia PostgreSQL con un volumen y ejecuta las migraciones una vez mediante un `Job`. Luego aplica el `Deployment` con dos réplicas y su `Service`. Ambos pods reciben la misma `DATABASE_URL` y Kubernetes usa `/health` para comprobar que están listos. El script conserva el volumen y las credenciales entre despliegues.

Cada réplica tiene `MAX_WORKERS=2` y un límite de memoria de `256Mi`, en línea con la configuración base de la API. Los workers procesan un lote dentro de un pod. Las réplicas son las dos instancias que pueden atender peticiones.

### 6.3. Probar las dos APIs y guardar evidencia

```powershell
.\floci\probar.ps1 -Contenedor $nodo -ImagenEsperada $imagen | Tee-Object -Variable evidencia
$evidencia | Set-Content -LiteralPath .\floci\evidencia-sprint2.txt -Encoding utf8
```

La prueba debe terminar en `OK`. La corrida de referencia quedó guardada en [evidencia-sprint2.txt](evidencia-sprint2.txt). Esta es la secuencia que registra:

1. `kubectl` muestra la imagen esperada, el Deployment en `2/2` y los dos destinos del Service. Cada pod y el Service responden `200` en `/health` con `baseDatos=ok`.
2. Desde el primer pod se llama a `POST /activos/consulta` con `X-Equipo-Consumidor: equipo-2`. Inventario devuelve dos activos de `PL-001`, uno de otra planta y un ID desconocido.
3. El primer pod recibe cuatro lecturas en modo secuencial y reporta un worker efectivo. El segundo recibe un lote equivalente en modo paralelo y reporta dos workers efectivos. Cada petición procesa dos lecturas y descarta las otras dos.
4. Para cada lote, la réplica que no recibió el POST consulta por `GET /telemetria/{plantaId}` y recupera las dos lecturas válidas con sus valores. Cada lote usa una métrica única que permite localizarlo al repetir la prueba.

Los IDs válidos son `PL-001-BB-01` y `PL-001-PS-01`. Hacen falta dos activos distintos porque el procesamiento reparte el lote por activo. Si cambian los datos de prueba, pasa `-Planta`, `-ActivoValido`, `-SegundoActivoValido`, `-ActivoOtraPlanta` y `-ActivoDesconocido` a `probar.ps1`. La prueba omite `estadoReportado` y solo lee Inventario.

Esta prueba verifica el funcionamiento en Kubernetes con lotes pequeños. `duracionMs` mide la etapa de procesamiento. Para comparar rendimiento con lotes grandes, consulta las [mediciones del equipo](../benchmarks/evidencias/benchmark-30000/README.md).

### 6.4. Actualizar o diagnosticar el despliegue

Para probar una versión posterior, ejecuta `git fetch origin`, consulta `git rev-parse origin/main` y usa ese SHA como `$commit`. Repite la construcción, el despliegue y la prueba. Si el Equipo 1 cambia de URL, actualiza `$inventario` y ejecuta de nuevo `desplegar.ps1`. El script renueva los pods cuando cambia la imagen o la URL.

```powershell
docker exec $nodo kubectl -n voltrix get pods,job,pvc
docker exec $nodo kubectl -n voltrix get events --sort-by=.lastTimestamp
docker exec $nodo kubectl -n voltrix logs -l app=telemetria --prefix=true --tail=40
```

`ImagePullBackOff` indica que el nodo no encuentra o no puede descargar la imagen. Revisa la etiqueta y la importación o el acceso al registro. Si falla la consulta a Inventario, revisa la URL y la salida HTTP de `probar.ps1`. Puedes volver a ejecutar la guía sobre el mismo clúster para conservar las lecturas de PostgreSQL.
