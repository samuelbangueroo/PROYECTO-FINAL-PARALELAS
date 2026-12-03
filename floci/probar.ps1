[CmdletBinding()]
param(
    [string]$Contenedor = 'floci-aws-eks-voltrix-sprint2',
    [string]$Espacio = 'voltrix',
    [string]$Planta = 'PL-001',
    [string]$ActivoValido = 'PL-001-PS-07',
    [string]$ActivoOtraPlanta = 'PL-002-TB-01',
    [string]$ActivoDesconocido = 'PL-999-PS-01'
)

$ErrorActionPreference = 'Stop'

function Invoke-Kubectl {
    docker exec $Contenedor kubectl -n $Espacio @args
    if ($LASTEXITCODE -ne 0) { throw "kubectl termino con codigo $LASTEXITCODE." }
}

$clienteHttp = @'
import base64
import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

destino, ruta, datos = sys.argv[1:]
if destino == "inventario":
    base = os.environ["INVENTARIO_URL"].rstrip("/")
    equipo = "equipo-2"
else:
    base = "http://telemetria:8080" if destino == "servicio" else "http://127.0.0.1:8080"
    equipo = "equipo-3"

headers = {"Accept": "application/json", "X-Equipo-Consumidor": equipo}
cuerpo = None
if datos != "-":
    cuerpo = base64.b64decode(datos)
    headers["Content-Type"] = "application/json"
peticion = Request(base + ruta, data=cuerpo, headers=headers)
try:
    with urlopen(peticion, timeout=20) as respuesta:
        print(json.dumps({
            "status": respuesta.status,
            "requestId": respuesta.headers.get("X-Request-Id"),
            "body": json.load(respuesta),
        }))
except HTTPError as error:
    sys.exit(f"{destino} {ruta} devolvio HTTP {error.code}: {error.read(600).decode(errors='replace')}")
'@

function Invoke-ApiEnPod([string]$Pod, [string]$Destino, [string]$Ruta, [hashtable]$Cuerpo) {
    $datos = '-'
    if ($null -ne $Cuerpo) {
        $json = $Cuerpo | ConvertTo-Json -Depth 6 -Compress
        $datos = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json))
    }
    $salida = $clienteHttp | docker exec -i $Contenedor kubectl -n $Espacio exec -i $Pod -- python - $Destino $Ruta $datos
    if ($LASTEXITCODE -ne 0) { throw "Fallo la prueba de $Destino $Ruta desde $Pod." }
    $salida | ConvertFrom-Json
}

"Prueba Floci UTC: $([DateTime]::UtcNow.ToString('o'))"
Invoke-Kubectl rollout status deployment/telemetria --timeout=120s
Invoke-Kubectl get deployment telemetria
Invoke-Kubectl get pods -l app=telemetria -o wide
Invoke-Kubectl get pvc postgres
Invoke-Kubectl get endpointslice -l kubernetes.io/service-name=telemetria
$deploy = Invoke-Kubectl get deployment telemetria -o json | ConvertFrom-Json
"Imagen: $($deploy.spec.template.spec.containers[0].image)"
$config = Invoke-Kubectl get configmap telemetria-config -o json | ConvertFrom-Json
"Inventario: $($config.data.INVENTARIO_URL)"

$slices = Invoke-Kubectl get endpointslice -l kubernetes.io/service-name=telemetria -o json | ConvertFrom-Json
$pods = @($slices.items | ForEach-Object { $_.endpoints } |
    Where-Object { $_.conditions.ready -and $_.targetRef.kind -eq 'Pod' } |
    ForEach-Object { $_.targetRef.name } | Sort-Object -Unique)
if ($deploy.status.readyReplicas -ne 2 -or $pods.Count -ne 2) {
    throw 'Se requieren dos replicas listas y dos pods disponibles en el Service.'
}

$escritura, $lectura = $pods
foreach ($pod in $pods) {
    $salud = Invoke-ApiEnPod $pod telemetria '/health'
    if ($salud.status -ne 200 -or $salud.body.baseDatos -ne 'ok') {
        throw "$pod no reporta PostgreSQL disponible."
    }
    "GET /health en ${pod}: $($salud | ConvertTo-Json -Depth 6 -Compress)"
}
$saludServicio = Invoke-ApiEnPod $escritura servicio '/health'
if ($saludServicio.status -ne 200 -or $saludServicio.body.baseDatos -ne 'ok') {
    throw 'El Service telemetria no responde con PostgreSQL disponible.'
}
"GET /health por el Service: $($saludServicio | ConvertTo-Json -Depth 6 -Compress)"

$ids = @($ActivoValido, $ActivoOtraPlanta, $ActivoDesconocido)
$inventario = Invoke-ApiEnPod $escritura inventario '/activos/consulta' @{ ids = $ids }
$encontrados = @($inventario.body.encontrados)
if ($inventario.status -ne 200 -or
    !($encontrados | Where-Object { $_.id -ceq $ActivoValido -and $_.plantaId -ceq $Planta }) -or
    !($encontrados | Where-Object { $_.id -ceq $ActivoOtraPlanta -and $_.plantaId -cne $Planta }) -or
    $inventario.body.desconocidos -cnotcontains $ActivoDesconocido) {
    throw 'Inventario no confirmo el activo valido, el de otra planta y el desconocido esperados.'
}
"POST /activos/consulta desde ${escritura}: $($inventario | ConvertTo-Json -Depth 8 -Compress)"

$metrica = "floci-prueba-$([Guid]::NewGuid().ToString('N'))"
$fecha = [DateTime]::UtcNow.ToString('o')
$lote = @{
    lecturas = @($ids | ForEach-Object {
        @{ plantaId = $Planta; activoId = $_; fechaHora = $fecha; metrica = $metrica; valor = 250; unidad = 'W' }
    })
}
$registro = Invoke-ApiEnPod $escritura telemetria '/telemetria?modo=secuencial&workers=1' $lote
"POST /telemetria en ${escritura}: $($registro | ConvertTo-Json -Depth 8 -Compress)"
if ($registro.status -ne 200 -or $registro.body.recibidas -ne 3 -or
    $registro.body.procesadas -ne 1 -or $registro.body.descartadas -ne 2 -or
    $registro.body.activosInvalidos -cnotcontains $ActivoOtraPlanta -or
    $registro.body.activosInvalidos -cnotcontains $ActivoDesconocido) {
    throw 'Telemetria debe procesar una lectura y descartar las otras dos.'
}

$guardadas = Invoke-ApiEnPod $lectura telemetria "/telemetria/$([uri]::EscapeDataString($Planta))?metrica=$metrica"
$filas = @($guardadas.body)
"GET /telemetria/$Planta en ${lectura}: $($guardadas | ConvertTo-Json -Depth 8 -Compress)"
if ($guardadas.status -ne 200 -or $filas.Count -ne 1 -or $filas[0].activoId -cne $ActivoValido -or
    $filas[0].metrica -cne $metrica -or $filas[0].valor -ne 250) {
    throw 'La segunda replica debe recuperar solo la lectura valida guardada por la primera.'
}

'OK: dos replicas listas, consulta HTTP a Inventario y escritura/lectura entre pods con un PostgreSQL compartido.'
