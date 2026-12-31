@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
color 0B
title vVideosdownloaderPro v6.2.0 — Centro de Control Motor Local & Wi-Fi Movil

cd /d "%~dp0backend"
if not exist "logs" mkdir "logs"
set "LOG_FILE=%CD%\logs\motor_local.log"

:MENU
cls
echo ============================================================================
echo    vVideosdownloaderPro v6.2.0  ^|  CENTRO DE CONTROL PROFESIONAL (PC + MOVIL)
echo ============================================================================
echo   Motor: FastAPI + yt-dlp 2026 + FFmpeg H.264/HEVC + Boveda Encriptada AES
echo   Anti-Trafico: Max 40 req/min por IP  ^|  Hilos FFmpeg limitados (0 freeze)
echo ----------------------------------------------------------------------------
where deno >nul 2>&1 && (echo   [OK] JS Runtime: Deno detectado) || (
    where node >nul 2>&1 && (echo   [OK] JS Runtime: Node.js detectado para EJS 4K) || (echo   [AVISO] Instala Node.js o Deno para formatos 4K)
)
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do (
    set "LAN_IP=%%a"
    set "LAN_IP=!LAN_IP: =!"
    echo   [MOVIL WI-FI] iPhone/Android (misma red):  http://!LAN_IP!:8000
)
echo   [PC LOCAL]    Conexion automatica:         http://127.0.0.1:8000
echo   [LOGS]        Archivo de registro:         backend\logs\motor_local.log
echo ============================================================================
echo.
echo   [1] Iniciar Motor Local (Sin limite de tiempo — PC + Celulares Wi-Fi)
echo   [2] Iniciar con Temporizador Automatico (30 / 60 / 120 min o personalizado)
echo   [3] Ver ultimos logs y errores del motor
echo   [4] Limpiar archivos temporales y liberar disco
echo   [5] Salir
echo.
set /p "OPC=  Elige una opcion [1-5]: "

if "%OPC%"=="1" set "AUTO_SHUTDOWN_MINUTES=0" & goto START_ENGINE
if "%OPC%"=="2" goto CHOOSE_TIMER
if "%OPC%"=="3" goto VIEW_LOGS
if "%OPC%"=="4" goto CLEAN_TEMP
if "%OPC%"=="5" exit /b 0
goto MENU

:CHOOSE_TIMER
echo.
echo   Temporizador de apagado automatico:
echo     [1] 30 minutos
echo     [2] 60 minutos (1 hora)
echo     [3] 120 minutos (2 horas)
echo     [4] Ingresar minutos manualmente
set /p "TOPC=  Selecciona [1-4]: "
if "%TOPC%"=="1" set "AUTO_SHUTDOWN_MINUTES=30" & goto START_ENGINE
if "%TOPC%"=="2" set "AUTO_SHUTDOWN_MINUTES=60" & goto START_ENGINE
if "%TOPC%"=="3" set "AUTO_SHUTDOWN_MINUTES=120" & goto START_ENGINE
if "%TOPC%"=="4" (
    set "AUTO_SHUTDOWN_MINUTES="
    set /p "AUTO_SHUTDOWN_MINUTES=  Ingresa cantidad de minutos (ej. 45): "
    if "!AUTO_SHUTDOWN_MINUTES!"=="" set "AUTO_SHUTDOWN_MINUTES=60"
    goto START_ENGINE
)
goto MENU

:VIEW_LOGS
cls
echo === ULTIMAS 40 LINEAS DE %LOG_FILE% ===
echo.
if exist "%LOG_FILE%" (
    powershell -NoProfile -Command "Get-Content -Path '%LOG_FILE%' -Tail 40"
) else (
    echo [INFO] Todavia no se generaron logs.
)
echo.
pause
goto MENU

:CLEAN_TEMP
echo.
echo [LIMPIEZA] Eliminando archivos multimedia temporales...
for %%f in ("temp\*") do (
    if /i not "%%~nxf"==".gitkeep" del /f /q "%%f" 2>nul
)
echo [OK] Carpeta temp liberada correctamente.
timeout /t 2 >nul
goto MENU

:START_ENGINE
cls
set "ALLOWED_ORIGINS=*"
set "MAX_CONCURRENT_TASKS=3"
set "RATE_LIMIT_PER_MIN=40"
set "MAX_TEMP_MB=2000"
set "FFMPEG_TIMEOUT_SECONDS=240"

echo ============================================================================
echo   MOTOR LOCAL v6.2.0 ACTIVO (PC + iPhone/Android en tu Wi-Fi)
if not "%AUTO_SHUTDOWN_MINUTES%"=="0" echo   TEMPORIZADOR ACTIVO: apagado automatico en %AUTO_SHUTDOWN_MINUTES% minutos.
echo   Guardando logs en: %LOG_FILE%
echo   Presiona CTRL+C para detener manualmente.
echo ============================================================================
echo.
echo [%DATE% %TIME%] === INICIO MOTOR LOCAL v6.2.0 (timer=%AUTO_SHUTDOWN_MINUTES%m) === >> "%LOG_FILE%"

if exist "venv\Scripts\uvicorn.exe" (
    "venv\Scripts\uvicorn.exe" main:app --host 0.0.0.0 --port 8000 --log-level info 2>&1 | powershell -NoProfile -Command "$input | Tee-Object -FilePath '%LOG_FILE%' -Append"
) else (
    python -m uvicorn main:app --host 0.0.0.0 --port 8000 --log-level info 2>&1 | powershell -NoProfile -Command "$input | Tee-Object -FilePath '%LOG_FILE%' -Append"
)

echo [%DATE% %TIME%] === MOTOR DETENIDO === >> "%LOG_FILE%"
pause
goto MENU
