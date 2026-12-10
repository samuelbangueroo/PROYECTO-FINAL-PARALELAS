[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-z0-9][a-z0-9./:_@-]+$')]
    [string]$Imagen,

    [Parameter(Mandatory)]
    [uri]$InventarioUrl,

    [switch]$ImportarImagen,

    [string]$Contenedor = 'floci-aws-eks-voltrix-sprint2-final',
    [ValidateLength(1, 63)]
    [ValidatePattern('^[a-z0-9]([-a-z0-9]*[a-z0-9])?$')]
    [string]$Espacio = 'voltrix',

    [ValidateRange(2, 2147483647)]
    [int]$Replicas = 2
)

$ErrorActionPreference = 'Stop'

if (!$InventarioUrl.IsAbsoluteUri -or $InventarioUrl.Scheme -notin @('http', 'https') -or
    $InventarioUrl.UserInfo -or $InventarioUrl.Query -or $InventarioUrl.Fragment -or
    $InventarioUrl.IsLoopback) {
    throw 'Usa una URL base HTTP(S) de Inventario accesible desde los pods.'
}
$url = $InventarioUrl.AbsoluteUri.TrimEnd('/')

function Invoke-Docker {
    docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker termino con codigo $LASTEXITCODE." }
}

function Invoke-Kubectl {
    Invoke-Docker exec $Contenedor kubectl -n $Espacio @args
}

function Apply-KubectlYaml([string]$Yaml) {
    $Yaml | docker exec -i $Contenedor kubectl -n $Espacio apply -f -
    if ($LASTEXITCODE -ne 0) { throw 'kubectl no pudo aplicar el manifiesto.' }
}

Invoke-Kubectl wait --for=condition=Ready nodes --all --timeout=120s

if ($ImportarImagen) {
    $archivo = [IO.Path]::GetTempFileName()
    $rutaEnNodo = "/tmp/telemetria-$([Guid]::NewGuid().ToString('N')).tar"
    try {
        Invoke-Docker image save --output $archivo $Imagen
        Invoke-Docker cp $archivo "${Contenedor}:$rutaEnNodo"
        try {
            Invoke-Docker exec $Contenedor ctr -n k8s.io images import $rutaEnNodo
        } finally {
            Invoke-Docker exec $Contenedor rm -f $rutaEnNodo
        }
    } finally {
        Remove-Item -LiteralPath $archivo
    }
}

Apply-KubectlYaml (Invoke-Kubectl create namespace $Espacio --dry-run=client -o json | Out-String)

if (!(Invoke-Kubectl get secret telemetria-db --ignore-not-found -o name)) {
    $clave = [Guid]::NewGuid().ToString('N')
    $secreto = @{
        apiVersion = 'v1'
        kind = 'Secret'
        metadata = @{ name = 'telemetria-db' }
        type = 'Opaque'
        stringData = @{
            POSTGRES_PASSWORD = $clave
            DATABASE_URL = "postgresql+psycopg://telemetria:${clave}@postgres:5432/telemetria"
        }
    } | ConvertTo-Json -Depth 5
    $secreto | docker exec -i $Contenedor kubectl -n $Espacio create -f -
    if ($LASTEXITCODE -ne 0) { throw 'kubectl no pudo crear el Secret de la base.' }
}

Apply-KubectlYaml (Invoke-Kubectl create configmap telemetria-config "--from-literal=INVENTARIO_URL=$url" --dry-run=client -o json | Out-String)
$postgres = (Get-Content -Raw -LiteralPath "$PSScriptRoot/k8s/postgres.yaml").Replace('__ESPACIO__', $Espacio)
Apply-KubectlYaml $postgres
Invoke-Kubectl rollout status deployment/postgres --timeout=240s

$migracion = (Get-Content -Raw -LiteralPath "$PSScriptRoot/k8s/migracion.yaml").Replace('__IMAGEN_TELEMETRIA__', $Imagen)
$job = $migracion | docker exec -i $Contenedor kubectl -n $Espacio create -f - -o name
if ($LASTEXITCODE -ne 0) { throw 'kubectl no pudo crear el Job de migracion.' }
try {
    Invoke-Kubectl wait --for=condition=complete $job --timeout=200s
} catch {
    Invoke-Kubectl describe $job
    Invoke-Kubectl logs $job
    throw
}
Invoke-Kubectl logs $job

$sha = [System.Security.Cryptography.SHA256]::Create()
try {
    $hash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($url))).Replace('-', '').ToLowerInvariant()
} finally {
    $sha.Dispose()
}
$manifiesto = Get-Content -Raw -LiteralPath "$PSScriptRoot/k8s/telemetria.yaml"
$manifiesto = $manifiesto.Replace('__IMAGEN_TELEMETRIA__', $Imagen)
$manifiesto = $manifiesto.Replace('__HASH_CONFIG__', $hash).Replace('__REPLICAS_TELEMETRIA__', [string]$Replicas)
Apply-KubectlYaml $manifiesto
Invoke-Kubectl rollout status deployment/telemetria --timeout=240s
Invoke-Kubectl get 'deployment,service,pvc'
