# Convenience local startup: verify DB, migrate, build frontend (production),
# start the backend in a new window, wait for /healthz, print URLs.
# Production mode serves everything from FastAPI on :8000 (single process),
# which is the recommended local deployment. For HMR development use
# start_backend.ps1 + start_frontend.ps1 in separate terminals.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "Virtual environment missing. Run .\scripts\setup.ps1 first."
}
$py = ".\.venv\Scripts\python.exe"

# If DATABASE_URL points at PostgreSQL, check the server is reachable first.
$dbUrl = $env:DATABASE_URL
if (-not $dbUrl -and (Test-Path ".env")) {
    $line = Get-Content ".env" | Where-Object { $_ -match '^\s*DATABASE_URL\s*=' } | Select-Object -First 1
    if ($line) { $dbUrl = ($line -split '=', 2)[1].Trim() }
}
if ($dbUrl -match 'postgres') {
    Write-Host "DATABASE_URL is PostgreSQL — verifying reachability ..."
    & $py -c "import os,sys; sys.path.insert(0,'.'); from db.session import resolve_database_url, create_engine_from_url; e=create_engine_from_url(resolve_database_url(database_url=os.getenv('DATABASE_URL') or None)); c=e.connect(); c.close(); print('PostgreSQL reachable')"
    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL specified by DATABASE_URL is not reachable. Install/start PostgreSQL or unset DATABASE_URL for SQLite local dev."
    }
}

Write-Host "Applying database migrations ..."
& $py -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Alembic migration failed." }

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "Building frontend ..."
    Push-Location frontend
    npm run build
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Frontend build failed." }
    Pop-Location
}

Write-Host "Starting backend in a new window on http://127.0.0.1:8000 ..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$PWD'; & '.\.venv\Scripts\python.exe' -m uvicorn api.main:app --host 127.0.0.1 --port 8000"

$healthy = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/healthz" -TimeoutSec 2
        if ($resp.status -eq "ok") { $healthy = $true; break }
    } catch { }
}
if (-not $healthy) {
    throw "Backend did not become healthy within 30s. Check the backend window for errors."
}
Write-Host ""
Write-Host "FestivalGuard AI is running:"
Write-Host "  App:      http://127.0.0.1:8000"
Write-Host "  API docs: http://127.0.0.1:8000/docs"
Write-Host "Create the first admin (if none exists): .\.venv\Scripts\python.exe scripts\create_admin.py"
