param(
    [string]$BaseUrl = "https://dialogix.datawizable.com"
)

$ErrorActionPreference = "Stop"
$health = Invoke-WebRequest -Uri "$BaseUrl/api/v1/health" -UseBasicParsing
if ($health.StatusCode -ne 200) { throw "API liveness failed" }
$ready = Invoke-WebRequest -Uri "$BaseUrl/api/v1/health/ready" -UseBasicParsing
if ($ready.StatusCode -ne 200) { throw "API readiness failed" }
$web = Invoke-WebRequest -Uri $BaseUrl -UseBasicParsing
if ($web.StatusCode -ne 200) { throw "Frontend check failed" }
if ($ready.Headers["Strict-Transport-Security"] -notmatch "max-age") { throw "HSTS header is missing" }
if ($ready.Headers["X-Content-Type-Options"] -ne "nosniff") { throw "MIME protection header is missing" }
Write-Host "Dialogix HTTPS, frontend, API liveness, readiness and security-header checks passed."
