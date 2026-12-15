@echo off
setlocal
chcp 65001 >nul
title Nexus Local AI

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"

set "PY=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [ERRO] Ambiente virtual nao encontrado em "%ROOT%\backend\.venv"
  pause
  exit /b 1
)

for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":8000 .*LISTENING" /C:":8000 .*ESCUTANDO"') do taskkill /PID %%P /T /F >nul 2>&1

set "LAN_IP="
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } | Select-Object -First 1 -ExpandProperty IPAddress)" 2^>nul`) do set "LAN_IP=%%I"

cls
echo.
echo  ============================================================
echo    NEXUS LOCAL AI
echo  ============================================================
echo    Local         : http://127.0.0.1:8000
if defined LAN_IP (
  echo    Wi-Fi / Celular: http://%LAN_IP%:8000
)
echo    Motor Local   : Gerenciado automaticamente (porta 8080)
echo    Encerrar      : Pressione Ctrl+C
echo  ============================================================
echo.

cd /d "%ROOT%\backend"
"%PY%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-use-colors --no-access-log
