[CmdletBinding(DefaultParameterSetName = 'Completo')]
param(
    [ValidateLength(1, 63)]
    [ValidatePattern('^[a-z0-9]([-a-z0-9]*[a-z0-9])?$')]
    [string]$Cluster = 'voltrix-final',

    [Parameter(ParameterSetName = 'Completo')]
    [ValidatePattern('^[a-z0-9][a-z0-9./:_@-]+$')]
    [string]$Imagen,

    [Parameter(ParameterSetName = 'Completo')]
    [uri]$InventarioUrl = 'http://inventario-voltrix.duckdns.org:7060',

    [Parameter(ParameterSetName = 'Completo')]
    [ValidateRange(2, 2147483647)]
    [int]$Replicas = 2,

    [Parameter(ParameterSetName = 'Completo')]
    [switch]$ImportarImagen,

    [Parameter(ParameterSetName = 'Completo')]
    [switch]$OmitirPrueba,

    [Parameter(ParameterSetName = 'Completo')]
    [string]$ActivoPruebaEstado,

    [Parameter(Mandatory, ParameterSetName = 'SoloCluster')]
    [switch]$SoloCluster
)

$ErrorActionPreference = 'Stop'
$floci = 'http://127.0.0.1:4566'

function Invoke-Docker {
    docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker termino con codigo $LASTEXITCODE." }
}

function Get-FlociCluster {
    try {
        (Invoke-RestMethod $rutaCluster -UseBasicParsing -TimeoutSec 10).cluster
    } catch {
        if ([int]$_.Exception.Response.StatusCode -ne 404) { throw }
    }
}

function Invoke-FlociIam([string]$Accion, [hashtable]$Cuerpo) {
    $Cuerpo.Action = $Accion
    $Cuerpo.Version = '2010-05-08'
    $respuesta = Invoke-WebRequest $floci -Method Post -UseBasicParsing -TimeoutSec 15 `
        -ContentType 'application/x-www-form-urlencoded' -Body $Cuerpo
    [xml]$respuesta.Content
}

function Get-OrCreateFlociRoleArn {
    try {
        $rol = Invoke-FlociIam 'GetRole' @{ RoleName = $Cluster }
    } catch {
        if ([int]$_.Exception.Response.StatusCode -ne 404) { throw }

        # El cluster local solo necesita que EKS pueda asumir el rol simulado.
        $confianza = @{
            Version = '2012-10-17'
            Statement = @(@{
                Effect = 'Allow'
                Principal = @{ Service = 'eks.amazonaws.com' }
                Action = 'sts:AssumeRole'
            })
        } | ConvertTo-Json -Depth 5 -Compress
        try {
            $rol = Invoke-FlociIam 'CreateRole' @{ RoleName = $Cluster; AssumeRolePolicyDocument = $confianza }
        } catch {
            if ([int]$_.Exception.Response.StatusCode -ne 409) { throw }
            $rol = Invoke-FlociIam 'GetRole' @{ RoleName = $Cluster }
        }
    }

    $arn = $rol.SelectSingleNode("//*[local-name()='Role']/*[local-name()='Arn']")
    if (!$arn -or !$arn.InnerText) { throw "IAM de Floci no devolvio el ARN del rol $Cluster." }
    $arn.InnerText
}

if ($ActivoPruebaEstado -and $ActivoPruebaEstado -cnotmatch '\A[A-Za-z0-9_-]{1,64}\z') {
    throw 'ActivoPruebaEstado debe ser el ID de Inventario (1 a 64 letras, numeros, guiones o guiones bajos).'
}
if ($OmitirPrueba -and $ActivoPruebaEstado) {
    throw 'Usa -ActivoPruebaEstado con la prueba habilitada.'
}
if ((Invoke-Docker info --format '{{.OSType}}') -ne 'linux') {
    throw 'Abre Docker Desktop con el motor de contenedores Linux.'
}
if ($ImportarImagen -and !$Imagen) {
    throw 'Especifica la etiqueta local con -Imagen al usar -ImportarImagen.'
}
if (!$SoloCluster -and !$Imagen) {
    $referencia = git -C $PSScriptRoot ls-remote --exit-code origin refs/heads/main
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo consultar main en origin. Puedes indicar una etiqueta con -Imagen.' }
    $commit = ($referencia -split '\s+')[0]
    $Imagen = "ghcr.io/samuelbangueroo/proyecto-final-paralelas:${commit}"
}
if ($Imagen) { "Imagen de Telemetria: $Imagen" }

Invoke-Docker compose -f (Join-Path $PSScriptRoot 'compose.yml') up -d --wait --wait-timeout 120
Invoke-RestMethod "$floci/_floci/health" -UseBasicParsing -TimeoutSec 10 | Out-Null

$nombreBase = $Cluster
$numero = 1
while ($true) {
    $rutaCluster = "$floci/clusters/$Cluster"
    $nodo = "floci-aws-eks-$Cluster"
    $estado = Get-FlociCluster
    if ($estado -or !(Invoke-Docker ps -a --filter "name=^/${nodo}$" --format '{{.Names}}')) { break }

    # Conserva los contenedores y los datos de los clusters que Floci perdio.
    $numero++
    $sufijo = "-$numero"
    $prefijo = $nombreBase.Substring(0, [Math]::Min($nombreBase.Length, 63 - $sufijo.Length)).TrimEnd('-')
    $Cluster = "$prefijo$sufijo"
}
if ($Cluster -ne $nombreBase) {
    "Docker conserva un cluster que Floci no tiene registrado. Se usara $Cluster."
}

if (!$estado) {
    $solicitud = @{
        name = $Cluster
        roleArn = Get-OrCreateFlociRoleArn
        resourcesVpcConfig = @{ subnetIds = @(); securityGroupIds = @() }
    } | ConvertTo-Json -Depth 4
    "Solicitando el cluster $Cluster. La primera descarga de K3s puede tardar varios minutos."
    try {
        Invoke-RestMethod "$floci/clusters" -Method Post -UseBasicParsing -TimeoutSec 300 `
            -ContentType 'application/json' -Body $solicitud | Out-Null
    } catch {
        $codigo = [int]$_.Exception.Response.StatusCode
        if ($codigo -ne 409) {
            if ($codigo -ne 0 -or !(Get-FlociCluster)) { throw }
            Write-Warning "Floci registro $Cluster aunque la solicitud no devolvio una respuesta. El script esperara a que este ACTIVE."
        }
    }
}

"Esperando que Floci active $Cluster."
$limite = [DateTime]::UtcNow.AddSeconds(240)
do {
    $estado = Get-FlociCluster
    if ($estado.status -eq 'ACTIVE') { break }
    if ($estado.status -in @('FAILED', 'DELETING')) {
        throw "Floci reporta el cluster ${Cluster} en estado $($estado.status)."
    }
    Start-Sleep -Seconds 2
} while ([DateTime]::UtcNow -lt $limite)
if ($estado.status -ne 'ACTIVE') { throw "Floci no activo el cluster $Cluster a tiempo." }

"Cluster $($estado.name) $($estado.status) en $($estado.endpoint)"
"Contenedor de Kubernetes: $nodo"
Invoke-Docker exec $nodo kubectl wait --for=condition=Ready nodes --all --timeout=120s
Invoke-Docker exec $nodo kubectl get nodes -o wide

if ($SoloCluster) { return }

& "$PSScriptRoot/desplegar.ps1" -Contenedor $nodo -Imagen $Imagen -InventarioUrl $InventarioUrl `
    -Replicas $Replicas -ImportarImagen:$ImportarImagen

if (!$OmitirPrueba) {
    & "$PSScriptRoot/probar.ps1" -Contenedor $nodo -ImagenEsperada $Imagen -ActivoPruebaEstado $ActivoPruebaEstado
}
