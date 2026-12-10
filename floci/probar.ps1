[CmdletBinding()]
param(
    [string]$Contenedor = 'floci-aws-eks-voltrix-sprint2-final',
    [string]$Espacio = 'voltrix',
    [string]$ImagenEsperada,
    [string]$Planta = 'PL-001',
    [string]$ActivoValido = 'PL-001-BB-01',
    [string]$SegundoActivoValido = 'PL-001-PS-01',
    [string]$ActivoOtraPlanta = 'PL-002-TB-01',
    [string]$ActivoDesconocido = 'PL-999-PS-01',
    [string]$ActivoPruebaEstado
)

$ErrorActionPreference = 'Stop'
if ($ActivoPruebaEstado -and $ActivoPruebaEstado -cnotmatch '\A[A-Za-z0-9_-]{1,64}\z') {
    throw 'ActivoPruebaEstado debe ser el ID de Inventario (1 a 64 letras, numeros, guiones o guiones bajos).'
}
$ids = @($ActivoValido, $SegundoActivoValido, $ActivoOtraPlanta, $ActivoDesconocido)
if (@($ids | Sort-Object -Unique).Count -ne 4) {
    throw 'Usa cuatro activos distintos: dos de la planta, uno de otra planta y uno inexistente.'
}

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
$imagen = $deploy.spec.template.spec.containers[0].image
"Imagen: $imagen"
if ($ImagenEsperada -and $imagen -cne $ImagenEsperada) {
    throw "El Deployment usa $imagen y se esperaba $ImagenEsperada."
}
$config = Invoke-Kubectl get configmap telemetria-config -o json | ConvertFrom-Json
"Inventario: $($config.data.INVENTARIO_URL)"

$replicas = $deploy.spec.replicas
if ($replicas -lt 2 -or $deploy.status.readyReplicas -ne $replicas) {
    throw "Deben estar listas las $replicas replicas configuradas y haber al menos dos."
}

$limite = [DateTime]::UtcNow.AddSeconds(30)
do {
    $slices = Invoke-Kubectl get endpointslice -l kubernetes.io/service-name=telemetria -o json | ConvertFrom-Json
    $pods = @($slices.items | ForEach-Object { $_.endpoints } |
        Where-Object { $_.conditions.ready -and $_.targetRef.kind -eq 'Pod' } |
        ForEach-Object { $_.targetRef.name } | Sort-Object -Unique)
    if ($pods.Count -eq $replicas) { break }
    Start-Sleep -Seconds 1
} while ([DateTime]::UtcNow -lt $limite)
if ($pods.Count -ne $replicas) {
    throw "El Service tiene $($pods.Count) pods listos y el Deployment requiere $replicas."
}

$podA = $pods[0]
$podB = $pods[1]
foreach ($pod in $pods) {
    $salud = Invoke-ApiEnPod $pod telemetria '/health'
    if ($salud.status -ne 200 -or $salud.body.baseDatos -ne 'ok') {
        throw "$pod no reporta PostgreSQL disponible."
    }
    "GET /health en ${pod}: $($salud | ConvertTo-Json -Depth 6 -Compress)"
}
$saludServicio = Invoke-ApiEnPod $podA servicio '/health'
if ($saludServicio.status -ne 200 -or $saludServicio.body.baseDatos -ne 'ok') {
    throw 'El Service telemetria no responde con PostgreSQL disponible.'
}
"GET /health por el Service: $($saludServicio | ConvertTo-Json -Depth 6 -Compress)"

$inventario = Invoke-ApiEnPod $podA inventario '/activos/consulta' @{ ids = $ids }
$encontrados = @($inventario.body.encontrados)
$validos = @($encontrados | Where-Object { $_.plantaId -ceq $Planta }).id
$otraPlanta = $encontrados | Where-Object { $_.id -ceq $ActivoOtraPlanta -and $_.plantaId -cne $Planta }
"POST /activos/consulta desde ${podA}: $($inventario | ConvertTo-Json -Depth 8 -Compress)"
if ($inventario.status -ne 200 -or $validos -cnotcontains $ActivoValido -or
    $validos -cnotcontains $SegundoActivoValido -or !$otraPlanta -or
    $inventario.body.desconocidos -cnotcontains $ActivoDesconocido) {
    throw 'Inventario debe confirmar los dos activos validos, el de otra planta y el desconocido.'
}

$marca = "floci-prueba-$([Guid]::NewGuid().ToString('N'))"
$fecha = [DateTime]::UtcNow.ToString('o')
$casos = @(
    @{ modo = 'secuencial'; workers = 1; escritura = $podA; lectura = $podB },
    @{ modo = 'paralelo'; workers = 2; escritura = $podB; lectura = $podA }
)

foreach ($caso in $casos) {
    $modo = $caso.modo
    $metrica = "$marca-$modo"
    $lecturas = @(for ($i = 0; $i -lt $ids.Count; $i++) {
        @{ plantaId = $Planta; activoId = $ids[$i]; fechaHora = $fecha; metrica = $metrica; valor = (250 + 25 * $i); unidad = 'W' }
    })
    $ruta = "/telemetria?modo=$modo&workers=$($caso.workers)"
    $registro = Invoke-ApiEnPod $caso.escritura telemetria $ruta @{ lecturas = $lecturas }
    "POST $ruta en $($caso.escritura): $($registro | ConvertTo-Json -Depth 8 -Compress)"

    $resultado = $registro.body
    if ($registro.status -ne 200 -or $resultado.recibidas -ne 4 -or
        $resultado.procesadas -ne 2 -or $resultado.descartadas -ne 2 -or
        @($resultado.activosInvalidos).Count -ne 2 -or
        $resultado.activosInvalidos -cnotcontains $ActivoOtraPlanta -or
        $resultado.activosInvalidos -cnotcontains $ActivoDesconocido) {
        throw "El modo $modo debe procesar dos lecturas y descartar las dos invalidas."
    }
    $metricas = $resultado.metricas
    if ($metricas.modo -cne $modo -or $metricas.workers -ne $caso.workers -or
        $metricas.elementos -ne 2 -or $null -eq $metricas.duracionMs -or $metricas.duracionMs -lt 0) {
        throw "Las metricas no coinciden con $modo y $($caso.workers) workers efectivos."
    }

    $guardadas = Invoke-ApiEnPod $caso.lectura telemetria "/telemetria/$([uri]::EscapeDataString($Planta))?metrica=$metrica"
    $filas = @($guardadas.body)
    "GET /telemetria/$Planta ($modo) en $($caso.lectura): $($guardadas | ConvertTo-Json -Depth 8 -Compress)"
    if ($guardadas.status -ne 200 -or $filas.Count -ne 2) {
        throw "El otro pod debe recuperar las dos lecturas validas del modo $modo."
    }
    foreach ($esperada in $lecturas[0..1]) {
        if (!($filas | Where-Object {
            $_.plantaId -ceq $esperada.plantaId -and $_.activoId -ceq $esperada.activoId -and
            $_.metrica -ceq $metrica -and $_.valor -eq $esperada.valor -and $_.unidad -ceq $esperada.unidad
        })) {
            throw "Falta la lectura de $($esperada.activoId) del modo $modo."
        }
    }
}

if ($ActivoPruebaEstado) {
    $solicitudActivo = @{ ids = @($ActivoPruebaEstado) }
    $antes = Invoke-ApiEnPod $podA inventario '/activos/consulta' $solicitudActivo
    "POST /activos/consulta antes del cambio: $($antes | ConvertTo-Json -Depth 8 -Compress)"
    $activos = @($antes.body.encontrados | Where-Object { $_.id -ceq $ActivoPruebaEstado })
    if ($antes.status -ne 200 -or $activos.Count -ne 1 -or !$activos[0].plantaId -or !$activos[0].actualizadoEn) {
        throw "Inventario no devolvio el activo de prueba $ActivoPruebaEstado con su planta y fecha de actualizacion."
    }

    $activo = $activos[0]
    $estadoNuevo = switch -CaseSensitive ($activo.estado) {
        'operativo' { 'en_mantenimiento' }
        'en_mantenimiento' { 'operativo' }
        'fuera_de_servicio' { 'en_mantenimiento' }
        default { throw "Estado de Inventario desconocido para ${ActivoPruebaEstado}: $($activo.estado)." }
    }
    $fechaEstado = [DateTime]::UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", [Globalization.CultureInfo]::InvariantCulture)
    if ([DateTimeOffset]$fechaEstado -le [DateTimeOffset]$activo.actualizadoEn) {
        throw "La hora de la lectura debe ser posterior a $($activo.actualizadoEn), el ultimo cambio de $ActivoPruebaEstado."
    }

    $lecturaEstado = @{
        plantaId = $activo.plantaId
        activoId = $ActivoPruebaEstado
        fechaHora = $fechaEstado
        metrica = "$marca-estado"
        valor = 250
        unidad = 'W'
        estadoReportado = $estadoNuevo
    }
    $rutaEstado = '/telemetria?modo=secuencial&workers=1'
    "Reportando $estadoNuevo para $ActivoPruebaEstado a las $fechaEstado mediante Telemetria."
    $respuestaEstado = Invoke-ApiEnPod $podA telemetria $rutaEstado @{ lecturas = @($lecturaEstado) }
    "POST $rutaEstado con estadoReportado: $($respuestaEstado | ConvertTo-Json -Depth 8 -Compress)"
    if ($respuestaEstado.status -ne 200 -or $respuestaEstado.body.procesadas -ne 1 -or $respuestaEstado.body.descartadas -ne 0) {
        throw "Telemetria no proceso la lectura con estadoReportado de $ActivoPruebaEstado."
    }

    $despues = Invoke-ApiEnPod $podB inventario '/activos/consulta' $solicitudActivo
    "POST /activos/consulta despues del cambio: $($despues | ConvertTo-Json -Depth 8 -Compress)"
    $actualizado = $despues.body.encontrados | Where-Object { $_.id -ceq $ActivoPruebaEstado }
    if ($despues.status -ne 200 -or $actualizado.estado -cne $estadoNuevo -or !$actualizado.actualizadoEn -or
        [DateTimeOffset]$actualizado.actualizadoEn -ne [DateTimeOffset]$fechaEstado) {
        throw "Inventario no confirmo el cambio de $ActivoPruebaEstado a $estadoNuevo con fecha $fechaEstado."
    }
    "OK: Inventario confirmo $($activo.estado) -> $estadoNuevo para $ActivoPruebaEstado con actualizadoEn=$fechaEstado."
}

"OK: $replicas replicas listas, consulta HTTP a Inventario, secuencial con 1 worker, paralelo con 2 y lecturas recuperadas desde el otro pod."
