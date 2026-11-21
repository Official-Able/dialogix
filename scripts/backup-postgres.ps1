param(
    [Parameter(Mandatory=$true)][string]$Destination
)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$destinationPath = [System.IO.Path]::GetFullPath($Destination)
$destinationParent = Split-Path -Parent $destinationPath
if (-not (Test-Path -LiteralPath $destinationParent)) {
    New-Item -ItemType Directory -Path $destinationParent -Force | Out-Null
}
Push-Location $root
try {
    docker compose --env-file .env.production -f compose.production.yaml exec -T postgres sh -c 'pg_dump --format=custom --no-owner --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" --file=/tmp/dialogix-backup.dump'
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL backup failed" }
    docker compose --env-file .env.production -f compose.production.yaml cp postgres:/tmp/dialogix-backup.dump $destinationPath
    if ($LASTEXITCODE -ne 0) { throw "Could not copy PostgreSQL backup from the container" }
    docker compose --env-file .env.production -f compose.production.yaml exec -T postgres rm -f /tmp/dialogix-backup.dump
    Get-FileHash -Algorithm SHA256 -LiteralPath $destinationPath
} finally {
    Pop-Location
}
