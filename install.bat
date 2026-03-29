@echo off
setlocal enabledelayedexpansion

echo.
echo ============================================================
echo   Transcription System - Installer
echo   RTX 4090 optimized
echo ============================================================
echo.

:: ---- Check Python ----
echo [1/6] Checking Python version...
for /f "tokens=2 delims= " %%V in ('python --version 2^>^&1') do set PYVER=%%V
echo  Detected: Python %PYVER%
echo %PYVER% | findstr /C:"3.10." >nul && goto :pyok
echo %PYVER% | findstr /C:"3.11." >nul && goto :pyok
echo.
echo  ERROR: Python 3.10 or 3.11 required. Found: %PYVER%
pause
exit /b 1
:pyok
echo  OK

:: ---- Check ffmpeg ----
echo.
echo [2/6] Checking ffmpeg...
where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo  ERROR: ffmpeg not found in PATH.
    echo  Install: winget install ffmpeg
    pause
    exit /b 1
)
echo  OK

:: ---- Check git ----
echo.
echo [3/6] Checking git...
where git >nul 2>&1
if errorlevel 1 (
    echo  ERROR: git not found in PATH.
    echo  Install: https://git-scm.com/download/win
    pause
    exit /b 1
)
echo  OK

:: ---- Create venv ----
echo.
echo [4/6] Creating virtual environment...
if exist .venv (
    echo  .venv exists, skipping.
) else (
    python -m venv .venv
    if errorlevel 1 (
        echo  ERROR: Failed to create venv.
        pause
        exit /b 1
    )
    echo  OK
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip setuptools wheel --quiet

:: ---- Force av to use pre-built wheel ----
set PIP_ONLY_BINARY=av

:: ---- Install whisperx + all deps from GitHub ----
echo.
echo [5/6] Installing whisperx and all dependencies from GitHub...
echo  (This will take a few minutes - downloading models and deps)
pip install git+https://github.com/m-bain/whisperX.git --quiet
if errorlevel 1 (
    echo  ERROR: whisperx install failed.
    pause
    exit /b 1
)
echo  OK - whisperx installed

:: ---- Install resemblyzer ----
echo.
echo  Installing resemblyzer...
pip install resemblyzer ffmpeg-python --quiet
if errorlevel 1 (
    echo  ERROR: resemblyzer install failed.
    pause
    exit /b 1
)
echo  OK

:: ---- Reinstall PyTorch with CUDA (overwrite CPU version) ----
echo.
echo [6/6] Installing PyTorch with CUDA support...
echo  (Large download ~2GB, be patient)

:: Use python to get torch version reliably
for /f "delims=" %%V in ('python -c "import torch; print(torch.__version__.split('+')[0])"') do set TORCHVER=%%V
echo  Detected torch version: %TORCHVER%

:: Try CUDA 12.8 first (torch 2.8+), fallback to 12.4, then 12.1
:: Uninstall CPU torch first so pip doesn't skip
pip uninstall torch torchaudio -y --quiet 2>nul

pip install torch==%TORCHVER% torchaudio==%TORCHVER% --index-url https://download.pytorch.org/whl/cu128 --no-cache-dir --quiet 2>nul
if errorlevel 1 (
    echo  cu128 not available, trying cu124...
    pip install torch==%TORCHVER% torchaudio --index-url https://download.pytorch.org/whl/cu124 --no-cache-dir --quiet 2>nul
    if errorlevel 1 (
        echo  cu124 not available, trying cu121...
        pip install torch==%TORCHVER% torchaudio --index-url https://download.pytorch.org/whl/cu121 --no-cache-dir --quiet
        if errorlevel 1 (
            echo  ERROR: Could not install PyTorch with CUDA.
            pause
            exit /b 1
        )
    )
)
echo  OK - PyTorch CUDA installed

:: ---- Remove torchvision if present (causes NMS error) ----
pip uninstall torchvision -y --quiet 2>nul

:: ---- Ensure setuptools<81 (resemblyzer/webrtcvad needs pkg_resources, removed in 82+) ----
pip install "setuptools<81" --quiet

:: ---- Install python-dotenv for .env config file ----
pip install python-dotenv --quiet

:: ---- Verify ----
echo.
echo ============================================================
echo  Verifying installation...
echo ============================================================
python -c "import torch; print('  torch:', torch.__version__); print('  CUDA:', torch.cuda.is_available()); print('  GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'N/A')"
python -c "import numpy; print('  numpy:', numpy.__version__)"
python -c "import whisperx; print('  whisperx: OK')"
python -c "from resemblyzer import VoiceEncoder; print('  resemblyzer: OK')"
python -c "import ffmpeg; print('  ffmpeg-python: OK')"

echo.
echo ============================================================
echo   Installation complete!
echo.
echo   FIRST-TIME SETUP for speaker diarization:
echo   1. Go to: https://hf.co/pyannote/speaker-diarization-3.1
echo   2. Accept the terms
echo   3. Get token from: https://hf.co/settings/tokens
echo   4. Run: set HF_TOKEN=hf_yourtoken
echo   5. Run transcribe.py once (models download ~1GB)
echo   6. After that, fully offline - no token needed
echo ============================================================
echo.
pause
