@echo off
setlocal
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":8000 .*LISTENING" /C:":8000 .*ESCUTANDO"') do taskkill /PID %%P /T /F >nul 2>&1
