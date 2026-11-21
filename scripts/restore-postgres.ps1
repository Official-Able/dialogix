param(
    [Parameter(Mandatory=$true)][string]$Backup,
    [switch]$ConfirmRestore
)
$ErrorActionPreference = "Stop"
if (-not $ConfirmRestore) { throw "Restore is destructive. Re-run with -ConfirmRestore after verifying the target environment." }
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$backupPath = (Resolve-Path -LiteralPath $Backup).Path
Push-Location $root
try {
    docker compose --env-file .env.production -f compose.production.yaml cp $backupPath postgres:/tmp/dialogix-restore.dump
    if ($LASTEXITCODE -ne 0) { throw "Could not copy backup into the PostgreSQL container" }
    docker compose --env-file .env.production -f compose.production.yaml exec -T postgres sh -c 'pg_restore --clean --if-exists --no-owner --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" /tmp/dialogix-restore.dump'
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL restore failed" }
    docker compose --env-file .env.production -f compose.production.yaml exec -T postgres rm -f /tmp/dialogix-restore.dump
} finally {
    Pop-Location
}
