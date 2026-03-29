@echo off
setlocal enabledelayedexpansion

:: ============================================================
::  run.bat — Run transcription
::  Usage:
::    run.bat "meeting.mkv"
::    run.bat "reunion_es.mkv"        (forces Spanish)
::    run.bat "standup_en.mp4"        (forces English)
::    HF_TOKEN=hf_xxx run.bat "..."   (first-time diarization)
:: ============================================================

if "%~1"=="" (
    echo.
    echo  Usage: run.bat "path\to\video.mkv"
    echo.
    echo  Language hints in filename:
    echo    meeting_es.mkv  -^> Spanish
    echo    meeting_en.mp4  -^> English
    echo    meeting.mkv     -^> auto-detect
    echo.
    exit /b 1
)

set "COPY_DEST=G:\OBS\videos"
set "OBSIDIAN_BASE=E:\Obsidian\Trick - Wolf\Meetings"
set "SOURCE_FILE=%~f1"
for %%I in ("%SOURCE_FILE%") do (
    set "SOURCE_EXT=%%~xI"
    set "SOURCE_NAME=%%~nxI"
    set "SOURCE_STEM=%%~nI"
)
for /f "delims=" %%I in ('powershell -NoProfile -Command "[guid]::NewGuid().ToString()"') do set "RUN_ID=%%I"
set "COPY_LOG=%TEMP%\codex-video-copy-%RUN_ID%.log"
set "UPLOAD_LINK_FILE=%TEMP%\codex-upload-link-%RUN_ID%.txt"
set "UPLOAD_LOG_FILE=%TEMP%\codex-upload-%RUN_ID%.log"
set "SOURCE_LINK="

if not exist .venv\Scripts\activate.bat (
    echo  ERROR: .venv not found. Run install.bat first.
    exit /b 1
)

for /f "usebackq delims=" %%I in (`"%~dp0.venv\Scripts\python.exe" "%~dp0print_config_value.py" paths.copied_video_dir 2^>nul`) do set "COPY_DEST=%%I"
for /f "usebackq delims=" %%I in (`"%~dp0.venv\Scripts\python.exe" "%~dp0print_config_value.py" paths.obsidian_base 2^>nul`) do set "OBSIDIAN_BASE=%%I"

for /f "delims=" %%I in ('powershell -NoProfile -Command "(Get-Date).ToString(\"o\")"') do set "RUN_STARTED_AT=%%I"
for /f "delims=" %%I in ('powershell -NoProfile -Command "(Get-Date).ToString(\"yyyy-MM\")"') do set "OUTPUT_MONTH=%%I"
set "OUTPUT_MD_FILE=%OBSIDIAN_BASE%\%OUTPUT_MONTH%\%SOURCE_STEM%.md"

call .venv\Scripts\activate.bat

if /i "%SOURCE_EXT%"==".mkv" (
    if not exist "%COPY_DEST%" mkdir "%COPY_DEST%"
    echo  Starting background copy to %COPY_DEST%\%SOURCE_NAME%
    start "codex-copy" /b powershell -NoProfile -ExecutionPolicy Bypass -Command ^
        "$src = '%SOURCE_FILE%'; " ^
        "$dst = Join-Path '%COPY_DEST%' '%SOURCE_NAME%'; " ^
        "$log = '%COPY_LOG%'; " ^
        "for ($i = 1; $i -le 20; $i++) { " ^
        "  try { Copy-Item -LiteralPath $src -Destination $dst -Force -ErrorAction Stop; Add-Content -Path $log -Value ('[' + (Get-Date -Format s) + '] OK ' + $dst); exit 0 } " ^
        "  catch { Add-Content -Path $log -Value ('[' + (Get-Date -Format s) + '] retry ' + $i + ': ' + $_.Exception.Message); Start-Sleep -Seconds 3 } " ^
        "} " ^
        "Add-Content -Path $log -Value ('[' + (Get-Date -Format s) + '] FAILED ' + $src); exit 1"
)

if exist "%UPLOAD_LINK_FILE%" del "%UPLOAD_LINK_FILE%"
if exist "%UPLOAD_LOG_FILE%" del "%UPLOAD_LOG_FILE%"
echo  Starting background upload
start "codex-upload-%RUN_ID%" /b cmd /c call "%~dp0upload.bat" "%SOURCE_FILE%" "%UPLOAD_LINK_FILE%" ^> "%UPLOAD_LOG_FILE%" 2^>^&1

:: Run transcription
echo.
echo  Starting transcription: %SOURCE_FILE%
echo.
set "SOURCE_LINK=%SOURCE_LINK%"
set "SOURCE_LINK_FILE=%UPLOAD_LINK_FILE%"
set "RUN_STARTED_AT=%RUN_STARTED_AT%"
python -W ignore::UserWarning transcribe.py "%SOURCE_FILE%"

if errorlevel 1 (
    echo.
    echo  Transcription failed. Check errors above.
    exit /b 1
)

if exist "%UPLOAD_LINK_FILE%" (
    set /p SOURCE_LINK=<"%UPLOAD_LINK_FILE%"
)

if defined SOURCE_LINK (
    "%~dp0.venv\Scripts\python.exe" "%~dp0update_meeting_link.py" "%OUTPUT_MD_FILE%" "%SOURCE_NAME%" "%SOURCE_LINK%"
) else (
    start "codex-linkwait-%RUN_ID%" /b powershell -NoProfile -ExecutionPolicy Bypass -Command ^
        "$linkFile = '%UPLOAD_LINK_FILE%'; " ^
        "$mdFile = '%OUTPUT_MD_FILE%'; " ^
        "$sourceName = '%SOURCE_NAME%'; " ^
        "$script = '%~dp0update_meeting_link.py'; " ^
        "$python = '%~dp0.venv\Scripts\python.exe'; " ^
        "for ($i = 1; $i -le 1200; $i++) { " ^
        "  if (Test-Path $linkFile) { " ^
        "    $link = (Get-Content -LiteralPath $linkFile -Raw).Trim(); " ^
        "    if ($link) { & $python $script $mdFile $sourceName $link; exit 0 } " ^
        "  } " ^
        "  Start-Sleep -Seconds 1 " ^
        "}"
)
