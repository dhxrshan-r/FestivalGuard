# Full local verification (env, DB/Alembic, models, datasets, API + inference
# smoke tests, frontend build). Exits non-zero on mandatory failures.
# Extra pass-through flags: -BuildFrontend, -RequirePostgres
param(
    [switch]$BuildFrontend,
    [switch]$RequirePostgres
)
$ErrorActionPreference = "Continue"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Error "Virtual environment missing. Run .\scripts\setup.ps1 first."
    exit 1
}
$argsList = @("scripts\verify_project.py")
if ($BuildFrontend) { $argsList += "--build-frontend" }
if ($RequirePostgres) { $argsList += "--require-postgres" }

& .\.venv\Scripts\python.exe @argsList
exit $LASTEXITCODE
