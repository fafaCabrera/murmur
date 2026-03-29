@echo off
setlocal enabledelayedexpansion

set "RCLONE=E:\claude\local-transcript - codex\rclone\rclone.exe"
set "FILE=%~1"
set "OUTPUT_LINK_FILE=%~2"
set "REMOTE_ROOT=gdrive:Meetings"
set "TEMP_LINK_FILE=%TEMP%\codex-rclone-link-%RANDOM%-%RANDOM%.txt"

if exist "%~dp0.venv\Scripts\python.exe" (
  for /f "usebackq delims=" %%I in (`"%~dp0.venv\Scripts\python.exe" "%~dp0print_config_value.py" paths.rclone_exe 2^>nul`) do set "RCLONE=%%I"
  for /f "usebackq delims=" %%I in (`"%~dp0.venv\Scripts\python.exe" "%~dp0print_config_value.py" upload.remote_root 2^>nul`) do set "REMOTE_ROOT=%%I"
)

:: Obtener nombre del archivo
for %%F in ("%FILE%") do (
    set "FILENAME=%%~nxF"
    set "FILESTEM=%%~nF"
)
set "REMOTE_PATH=%REMOTE_ROOT%/%FILESTEM%"

echo Subiendo %FILENAME%...

:: Subida con progreso claro
"%RCLONE%" copy "%FILE%" "%REMOTE_PATH%" ^
  --progress ^
  --stats=1s ^
  --stats-one-line ^
  --stats-unit=bits

if errorlevel 1 exit /b 1

:: pequeña espera para indexado
timeout /t 2 >nul

:: Obtener link (sin for /f problemático)
"%RCLONE%" link "%REMOTE_PATH%/%FILENAME%" > "%TEMP_LINK_FILE%"

set /p LINK=<"%TEMP_LINK_FILE%"
del "%TEMP_LINK_FILE%"

echo.
echo Archivo subido!
echo %LINK%

if not "%OUTPUT_LINK_FILE%"=="" (
    > "%OUTPUT_LINK_FILE%" echo %LINK%
)
