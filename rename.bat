@echo off
setlocal

if "%~1"=="" (
    echo Usage: rename.bat "path\to\transcript.md" [Speaker_2=Leo ...]
    exit /b 1
)

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo ERROR: .venv not found. Run install.bat first.
    exit /b 1
)

"%~dp0.venv\Scripts\python.exe" "%~dp0rename.py" %*
exit /b %errorlevel%
