# FestivalGuard AI — one-time local setup (Windows PowerShell)
# Creates .venv if missing, installs Python + frontend dependencies,
# seeds .env from the template if absent, and applies DB migrations.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment in .venv ..."
    python -m venv .venv
}
$py = ".\.venv\Scripts\python.exe"
if (-not $py) { throw "Python in .venv not found after setup." }

Write-Host "Installing Python dependencies ..."
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

if (-not (Test-Path ".env")) {
    Copy-Item .env.example .env
    Write-Host "Created .env from .env.example — set a strong FESTIVALGUARD_JWT_SECRET and passwords in it."
}

Write-Host "Installing frontend dependencies (npm) ..."
Push-Location frontend
npm install
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm install failed." }
Pop-Location

Write-Host "Applying database migrations (Alembic, additive — existing data preserved) ..."
& $py -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Alembic migration failed." }

Write-Host ""
Write-Host "Setup complete. Next steps:"
Write-Host "  1. Create the first admin:  .\.venv\Scripts\python.exe scripts\create_admin.py"
Write-Host "  2. Start everything:        .\scripts\start_system.ps1"
Write-Host "  Or backend only:            .\scripts\start_backend.ps1"
