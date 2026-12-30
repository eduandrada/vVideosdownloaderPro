@echo off
chcp 65001 >nul
title vVideosdownloaderPro v5.0.1 - Motor Local & Red Wi-Fi (0 Bloqueos)
echo ============================================================================
echo   vVideosdownloaderPro v5.0.1 - Motor Hibrido Automatico (PC + Wi-Fi Movil)
echo   yt-dlp 2026 + Boveda Encriptada AES + FFmpeg 0-CPU Copy + SHA-256
echo ============================================================================
echo.

cd /d "%~dp0backend"
set "ALLOWED_ORIGINS=*"

where deno >nul 2>&1 && (echo [OK] Deno detectado) || (
    where node >nul 2>&1 && (echo [OK] Node.js detectado para EJS) || (echo [AVISO] Instala Node.js o Deno para formatos 4K)
)

for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do (
    echo [WIFI] Direccion para iPhone/Android en la misma red: http://%%a:8000
)
echo [PC]   Direccion automatica en esta PC:              http://127.0.0.1:8000
echo.

if exist "venv\Scripts\uvicorn.exe" (
    "venv\Scripts\uvicorn.exe" main:app --host 0.0.0.0 --port 8000
) else (
    python -m uvicorn main:app --host 0.0.0.0 --port 8000
)

pause
