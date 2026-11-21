param(
    [string]$EnvironmentFile = ".env.production"
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$environmentPath = Join-Path $root $EnvironmentFile
if (-not (Test-Path -LiteralPath $environmentPath)) {
    throw "Missing $EnvironmentFile. Copy .env.production.example and add secrets on the VPS."
}

$required = @(
    "DIALOGIX_DATABASE_URL", "POSTGRES_PASSWORD", "DIALOGIX_CORS_ORIGINS",
    "DIALOGIX_ALLOWED_HOSTS", "DIALOGIX_PUBLIC_WEB_URL", "DIALOGIX_PUBLIC_API_URL",
    "DIALOGIX_AUTH_SECRET", "DIALOGIX_TELEGRAM_SESSION_KEY", "RESEND_API_KEY",
    "DIALOGIX_RESEND_FROM_EMAIL", "DIALOGIX_ADMIN_NOTIFICATION_EMAIL", "OPENAI_API_KEY",
    "PAYSTACK_PUBLIC_KEY", "PAYSTACK_SECRET_KEY"
)
$values = @{}
foreach ($line in Get-Content -LiteralPath $environmentPath) {
    if ($line -match '^\s*#' -or $line -notmatch '=') { continue }
    $name, $value = $line -split '=', 2
    $values[$name.Trim()] = $value.Trim()
}
$unsafeMarkers = @("", "CHANGE_ME", "GENERATE_A_LONG_RANDOM_SECRET", "GENERATE_A_FERNET_KEY")
$invalid = foreach ($name in $required) {
    if (-not $values.ContainsKey($name) -or $values[$name] -in $unsafeMarkers) { $name }
}
if ($invalid) { throw "Missing or placeholder production values: $($invalid -join ', ')" }
if ($values["DIALOGIX_PUBLIC_WEB_URL"] -ne "https://dialogix.datawizable.com") { throw "DIALOGIX_PUBLIC_WEB_URL must use the production HTTPS domain" }
if ($values["DIALOGIX_PUBLIC_API_URL"] -ne "https://dialogix.datawizable.com") { throw "DIALOGIX_PUBLIC_API_URL must use the production HTTPS domain" }
if ($values["DIALOGIX_CORS_ORIGINS"] -ne "https://dialogix.datawizable.com") { throw "Production CORS must contain only the Dialogix HTTPS origin" }
if ($values["DIALOGIX_AUTH_SECRET"].Length -lt 32) { throw "DIALOGIX_AUTH_SECRET must be at least 32 characters" }

Push-Location $root
try {
    docker compose --env-file $EnvironmentFile -f compose.production.yaml config --quiet
    if ($LASTEXITCODE -ne 0) { throw "Production Compose validation failed" }
    Write-Host "Production preflight passed. No containers were started."
} finally {
    Pop-Location
}
