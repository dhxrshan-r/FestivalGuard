# Start the Vite dev server for frontend/HMR development on http://localhost:5173
# (proxies /api to the FastAPI backend on :8000 — start the backend first).
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\frontend")

if (-not (Test-Path "node_modules")) {
    Write-Host "Installing frontend dependencies ..."
    npm install
    if ($LASTEXITCODE -ne 0) { throw "npm install failed." }
}
Write-Host "Starting Vite dev server on http://localhost:5173 (Ctrl+C to stop) ..."
npm run dev
