# Start the backend and frontend dev servers together (PowerShell, Windows).
# Requires: backend\.venv with requirements-dev.txt installed, and frontend\node_modules.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"

Start-Process -FilePath $py -ArgumentList "-m","uvicorn","app.main:app","--reload","--host","127.0.0.1","--port","8000" -WorkingDirectory (Join-Path $root "backend")
Start-Process -FilePath "npm.cmd" -ArgumentList "run","dev" -WorkingDirectory (Join-Path $root "frontend")
Write-Host "Backend:  http://127.0.0.1:8000/api/health"
Write-Host "Frontend: http://localhost:5173"
