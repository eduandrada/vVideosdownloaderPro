@echo off
chcp 65001 >nul
title vVideosdownloaderPro v4.0.0 - Motor Local Verificable (0 Bloqueos)
echo ============================================================================
echo   vVideosdownloaderPro v4.0.0 - Motor Local de Descarga Verificable
echo   yt-dlp + Deno/Node EJS + FFmpeg/FFprobe + Validacion SHA-256
echo ============================================================================
echo.

cd /d "%~dp0backend"
set "ALLOWED_ORIGINS=*"

where deno >nul 2>&1 && (echo [OK] Deno detectado en PATH) || (
    where node >nul 2>&1 && (echo [OK] Node.js detectado en PATH para EJS) || (echo [AVISO] Ni Deno ni Node.js detectados; instala Node.js o Deno para formatos 4K de YouTube)
)

if exist "venv\Scripts\uvicorn.exe" (
    echo [OK] Iniciando API v4.0.0 en http://127.0.0.1:8000 ...
    echo.
    echo  Abre https://vvideosdownloaderpro.onrender.com (se conectara automaticamente
    echo  al Motor Local PC si esta activo, o seleccionalo en Anti-Bloqueos).
    echo.
    "venv\Scripts\uvicorn.exe" main:app --host 127.0.0.1 --port 8000
) else (
    echo [INFO] Usando Python del sistema...
    python -m uvicorn main:app --host 127.0.0.1 --port 8000
)

pause
