@echo off
setlocal EnableExtensions EnableDelayedExpansion
title vVideosdownloaderPro v2.0.0 Beta Edition - Centro de Control Motor Local

:: Generar caracter ESC real para colores ANSI en Windows 10/11
for /f %%a in ('echo prompt $E ^| cmd') do set "ESC=%%a"
set "C_RST=%ESC%[0m"
set "C_CYN=%ESC%[96m"
set "C_MAG=%ESC%[95m"
set "C_GRN=%ESC%[92m"
set "C_YLW=%ESC%[93m"
set "C_RED=%ESC%[91m"
set "C_BLU=%ESC%[94m"
set "C_WHT=%ESC%[97m"
set "C_DIM=%ESC%[90m"
set "C_BLD=%ESC%[1m"

cd /d "%~dp0backend"
if errorlevel 1 (
    echo %C_RED%[ERROR] No se encontro la carpeta backend junto a este archivo.%C_RST%
    pause
    exit /b 1
)

if not exist "logs" mkdir "logs"
set "LOG_FILE=%CD%\logs\motor_local.log"
set "STARTUP_LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\vVideosdownloaderPro-MotorLocal.lnk"

:: Modo automatico (usado al iniciar con Windows)
if /i "%~1"=="--auto" (
    set "AUTO_SHUTDOWN_MINUTES=0"
    goto START_ENGINE
)

:MENU
cls
echo.
echo %C_MAG%  +==========================================================================+%C_RST%
echo %C_CYN%%C_BLD%  *   __     __  __     __  _       _                 ____                   *%C_RST%
echo %C_CYN%%C_BLD%  *   \ \   / /  \ \   / / (_)   __^| ^|  ___   ___    ^|  _ \  _ __   ___      *%C_RST%
echo %C_MAG%%C_BLD%  *    \ \ / /    \ \ / /  ^| ^|  / _` ^| / _ \ / _ \   ^| ^|_) ^|^| '__^| / _ \     *%C_RST%
echo %C_BLU%%C_BLD%  *     \ V /      \ V /   ^| ^| ^| (_^| ^|^|  __/^| (_) ^|  ^|  __/ ^| ^|   ^| (_) ^|    *%C_RST%
echo %C_GRN%%C_BLD%  *      \_/        \_/    ^|_^|  \__,_^| \___^| \___/   ^|_^|    ^|_^|    \___/     *%C_RST%
echo %C_YLW%%C_BLD%  *      vVideosdownloaderPro v2.0.0 Beta Edition  -  CENTRO DE CONTROL PRO ^(PC+MOVIL^)   *%C_RST%
echo %C_DIM%  *             Eduardo Andrada / Catamarca  -  Arquitectura 2027            *%C_RST%
echo %C_MAG%  +==========================================================================+%C_RST%
echo.

:: Detectar JS Runtime sin parentesis anidados
set "JS_STATUS=%C_YLW%[AVISO] Instala Node.js o Deno para formatos 4K%C_RST%"
where deno >nul 2>&1
if not errorlevel 1 set "JS_STATUS=%C_GRN%[OK] Deno detectado ^(EJS 4K listo^)%C_RST%"
where node >nul 2>&1
if not errorlevel 1 (
    where deno >nul 2>&1
    if errorlevel 1 set "JS_STATUS=%C_GRN%[OK] Node.js detectado ^(EJS 4K listo^)%C_RST%"
)

if exist "%STARTUP_LNK%" (
    set "AUTO_ST=%C_GRN%ACTIVADO ^(inicia con Windows^)%C_RST%"
) else (
    set "AUTO_ST=%C_DIM%Desactivado%C_RST%"
)

echo   %C_CYN%Motor:%C_RST%        %C_WHT%FastAPI + yt-dlp 2026 + FFmpeg H.264/HEVC + Boveda AES%C_RST%
echo   %C_CYN%Proteccion:%C_RST%   %C_WHT%Anti-Trafico 40 req/min - Hilos FFmpeg acotados ^(0 lag^)%C_RST%
echo   %C_CYN%JS Runtime:%C_RST%   !JS_STATUS!
echo   %C_CYN%Auto-Inicio:%C_RST%  !AUTO_ST!
echo %C_DIM%  ----------------------------------------------------------------------------%C_RST%
echo   %C_GRN%[PC LOCAL]%C_RST%     Conexion automatica:         %C_WHT%http://127.0.0.1:8000%C_RST%
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do (
    set "LAN_IP=%%a"
    set "LAN_IP=!LAN_IP: =!"
    echo   %C_MAG%[MOVIL WI-FI]%C_RST%  iPhone/Android ^(misma red^):  %C_YLW%http://!LAN_IP!:8000%C_RST%
)
echo   %C_BLU%[LOGS]%C_RST%         Registro de errores:         %C_DIM%backend\logs\motor_local.log%C_RST%
echo %C_MAG%  +==========================================================================+%C_RST%
echo.
echo   %C_GRN%[1]%C_RST% %C_WHT%Iniciar Motor Local ^(Sin limite - PC + Celulares Wi-Fi^)%C_RST%
echo   %C_CYN%[2]%C_RST% %C_WHT%Iniciar con Temporizador ^(30 / 60 / 120 min o personalizado^)%C_RST%
echo   %C_YLW%[3]%C_RST% %C_WHT%Ver ultimos logs y errores del motor%C_RST%
echo   %C_MAG%[4]%C_RST% %C_WHT%Limpiar archivos temporales y liberar disco%C_RST%
echo   %C_BLU%[5]%C_RST% %C_WHT%Integrar / Quitar inicio automatico con Windows%C_RST%
echo   %C_CYN%[6]%C_RST% %C_WHT%Abrir vVideosdownloaderPro en el navegador%C_RST%
echo   %C_RED%[7]%C_RST% %C_WHT%Salir%C_RST%
echo.
set "OPC="
set /p "OPC=  %C_CYN%Elige una opcion [1-7]: %C_RST%"
set "OPC=!OPC: =!"

if "!OPC!"=="1" (
    set "AUTO_SHUTDOWN_MINUTES=0"
    goto START_ENGINE
)
if "!OPC!"=="2" goto CHOOSE_TIMER
if "!OPC!"=="3" goto VIEW_LOGS
if "!OPC!"=="4" goto CLEAN_TEMP
if "!OPC!"=="5" goto TOGGLE_STARTUP
if "!OPC!"=="6" (
    start "" "https://vvideosdownloaderpro.onrender.com"
    goto MENU
)
if "!OPC!"=="7" exit /b 0
goto MENU

:CHOOSE_TIMER
echo.
echo   %C_CYN%%C_BLD%Temporizador de apagado automatico:%C_RST%
echo     %C_GRN%[1]%C_RST% 30 minutos
echo     %C_GRN%[2]%C_RST% 60 minutos ^(1 hora^)
echo     %C_GRN%[3]%C_RST% 120 minutos ^(2 horas^)
echo     %C_YLW%[4]%C_RST% Ingresar minutos manualmente
echo     %C_DIM%[5]%C_RST% Volver al menu
echo.
set "TOPC="
set /p "TOPC=  %C_CYN%Selecciona [1-5]: %C_RST%"
set "TOPC=!TOPC: =!"
if "!TOPC!"=="1" set "AUTO_SHUTDOWN_MINUTES=30" & goto START_ENGINE
if "!TOPC!"=="2" set "AUTO_SHUTDOWN_MINUTES=60" & goto START_ENGINE
if "!TOPC!"=="3" set "AUTO_SHUTDOWN_MINUTES=120" & goto START_ENGINE
if "!TOPC!"=="4" (
    set "AUTO_SHUTDOWN_MINUTES="
    set /p "AUTO_SHUTDOWN_MINUTES=  Ingresa cantidad de minutos ^(ej. 45^): "
    set "AUTO_SHUTDOWN_MINUTES=!AUTO_SHUTDOWN_MINUTES: =!"
    if "!AUTO_SHUTDOWN_MINUTES!"=="" set "AUTO_SHUTDOWN_MINUTES=60"
    goto START_ENGINE
)
goto MENU

:VIEW_LOGS
cls
echo %C_YLW%%C_BLD%=== ULTIMAS 40 LINEAS DE %LOG_FILE% ===%C_RST%
echo.
if exist "%LOG_FILE%" (
    powershell -NoProfile -Command "Get-Content -Path '%LOG_FILE%' -Tail 40"
) else (
    echo %C_DIM%[INFO] Todavia no se generaron logs.%C_RST%
)
echo.
pause
goto MENU

:CLEAN_TEMP
echo.
echo %C_MAG%[LIMPIEZA]%C_RST% Eliminando archivos multimedia temporales...
for %%f in ("temp\*") do (
    if /i not "%%~nxf"==".gitkeep" del /f /q "%%f" 2>nul
)
echo %C_GRN%[OK]%C_RST% Carpeta temp liberada correctamente.
timeout /t 2 >nul
goto MENU

:TOGGLE_STARTUP
echo.
if exist "%STARTUP_LNK%" (
    del /f /q "%STARTUP_LNK%" >nul 2>&1
    echo %C_YLW%[OK]%C_RST% Inicio automatico con Windows DESACTIVADO.
) else (
    powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%STARTUP_LNK%'); $s.TargetPath = '%~f0'; $s.Arguments = '--auto'; $s.WorkingDirectory = '%~dp0'; $s.WindowStyle = 7; $s.Save()"
    if exist "%STARTUP_LNK%" (
        echo %C_GRN%[OK]%C_RST% Integrado al inicio de Windows! El motor arrancara minimizado al encender tu PC.
    ) else (
        echo %C_RED%[ERROR]%C_RST% No se pudo crear el acceso directo en Inicio de Windows.
    )
)
timeout /t 3 >nul
goto MENU

:START_ENGINE
cls
set "ALLOWED_ORIGINS=*"
set "MAX_CONCURRENT_TASKS=2"
set "FFMPEG_THREADS=2"
set "LOW_RAM_MODE=1"
set "RATE_LIMIT_PER_MIN=40"
set "MAX_TEMP_MB=1200"
set "FFMPEG_TIMEOUT_SECONDS=240"

:: Liberar puerto 8000 de forma 100% confiable (independiente del idioma y sin requerir admin)
if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" free_ports.py 8000
) else (
    python free_ports.py 8000
)

:: Verificar MASTER_KEY en entorno o archivo .env (sin bloquear el arranque del motor)
set "MK_STATUS="
if defined MASTER_KEY (
    set "MK_STATUS=ENV"
) else (
    if exist ".env" (
        findstr /b /i "MASTER_KEY=" ".env" | findstr /r "MASTER_KEY=..*" >nul 2>&1
        if not errorlevel 1 set "MK_STATUS=DOTENV"
    )
    if not defined MK_STATUS if exist "..\.env" (
        findstr /b /i "MASTER_KEY=" "..\.env" | findstr /r "MASTER_KEY=..*" >nul 2>&1
        if not errorlevel 1 set "MK_STATUS=DOTENV"
    )
)
if "!MK_STATUS!"=="ENV" (
    echo   %C_GRN%[OK] MASTER_KEY activa desde el entorno ^(cifrado Fernet AES listo^).%C_RST%
) else if "!MK_STATUS!"=="DOTENV" (
    echo   %C_GRN%[OK] MASTER_KEY detectada en .env ^(el backend la cargara automaticamente^).%C_RST%
) else (
    echo   %C_YLW%[AVISO] MASTER_KEY no definida ^(solo necesaria para cifrar cookies.enc^).%C_RST%
    echo   %C_DIM%        Definala con: set MASTER_KEY=tu_clave_secreta  o en backend\.env ^(ver .env.example^).%C_RST%
)
echo.

echo %C_GRN%  +==========================================================================+%C_RST%
echo %C_GRN%%C_BLD%    MOTOR LOCAL v2.0.0 Beta Edition ACTIVO  -  PC + iPhone/Android en tu red Wi-Fi%C_RST%
if not "%AUTO_SHUTDOWN_MINUTES%"=="0" echo %C_YLW%    TEMPORIZADOR ACTIVO: apagado automatico en %AUTO_SHUTDOWN_MINUTES% minutos.%C_RST%
echo %C_CYN%    Logs en vivo:%C_RST% %LOG_FILE%
echo %C_DIM%    Presiona CTRL+C para detener y volver al menu.%C_RST%
echo %C_GRN%  +==========================================================================+%C_RST%
echo.
echo [%DATE% %TIME%] === INICIO MOTOR LOCAL v2.0.0 Beta Edition ^(timer=%AUTO_SHUTDOWN_MINUTES%m^) === >> "%LOG_FILE%"

if exist "venv\Scripts\uvicorn.exe" (
    "venv\Scripts\uvicorn.exe" main:app --host 0.0.0.0 --port 8000 --limit-concurrency 20 --timeout-keep-alive 15 --log-level info 2>&1 | powershell -NoProfile -Command "$input | Tee-Object -FilePath '%LOG_FILE%' -Append"
) else (
    python -m uvicorn main:app --host 0.0.0.0 --port 8000 --limit-concurrency 20 --timeout-keep-alive 15 --log-level info 2>&1 | powershell -NoProfile -Command "$input | Tee-Object -FilePath '%LOG_FILE%' -Append"
)

echo [%DATE% %TIME%] === MOTOR DETENIDO === >> "%LOG_FILE%"
echo.
echo %C_YLW%El motor se detuvo. Presiona una tecla para volver al menu...%C_RST%
pause >nul
goto MENU
