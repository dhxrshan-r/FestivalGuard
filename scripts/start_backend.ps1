# Start the FastAPI backend (serves the built React app from frontend/dist).
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "Virtual environment missing. Run .\scripts\setup.ps1 first."
}
$py = ".\.venv\Scripts\python.exe"

Write-Host "Applying database migrations ..."
& $py -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Alembic migration failed; backend not started." }

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "frontend/dist not found — building frontend first ..."
    Push-Location frontend
    npm run build
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Frontend build failed." }
    Pop-Location
}

Write-Host "Starting backend on http://127.0.0.1:8000 (Ctrl+C to stop) ..."
& $py -m uvicorn api.main:app --host 127.0.0.1 --port 8000
