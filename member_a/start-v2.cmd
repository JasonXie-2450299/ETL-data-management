@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -Command "try { $r=Invoke-RestMethod -Uri 'http://127.0.0.1:8766/api/catalog' -TimeoutSec 3 -ErrorAction Stop; if ($r.mode -eq 'opengauss' -and $r.version -eq 'movies-v2') {exit 0} } catch {} exit 1"
if not errorlevel 1 (
  start "" "http://127.0.0.1:8766/"
  exit /b 0
)
echo Movies DW v2 - open http://127.0.0.1:8766/ when ready
echo Press Ctrl+C to stop the query service.
wsl.exe -d Ubuntu -- bash env/start-ui.sh 8766 v2
if errorlevel 1 pause
