@echo off
chcp 65001 >nul
title vVideosdownloaderPro v3.1.0 - Motor Local (IP Residencial - 0 Bloqueos)
echo ============================================================================
echo   vVideosdownloaderPro v3.1.0 - Motor Local de Alto Rendimiento
echo   IP Residencial (Sin bloqueos de datacenter Render) + Node/Deno EJS
echo ============================================================================
echo.

cd /d "%~dp0backend"

set "ALLOWED_ORIGINS=*"

if exist "venv\Scripts\uvicorn.exe" (
    echo [OK] Usando entorno virtual backend\venv...
    echo [OK] Iniciando API en http://127.0.0.1:8000 ...
    echo.
    echo  Abre https://vvideosdownloaderpro.onrender.com y en "Anti-Bloqueos"
    echo  pulsa "Motor Local PC (0 Bloqueos)".
    echo.
    "venv\Scripts\uvicorn.exe" main:app --host 127.0.0.1 --port 8000
) else (
    echo [INFO] Usando Python del sistema...
    python -m uvicorn main:app --host 127.0.0.1 --port 8000
)

pause
