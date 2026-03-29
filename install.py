"""
install.py - Cross-platform installer for Murmur.
Works on Windows, macOS, and Linux.

Usage:
    python install.py
"""

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


WORKSPACE = Path(__file__).resolve().parent
VENV_DIR = WORKSPACE / ".venv"

# Platform-specific venv paths
if platform.system() == "Windows":
    VENV_PYTHON = VENV_DIR / "Scripts" / "python.exe"
    VENV_PIP = VENV_DIR / "Scripts" / "pip.exe"
else:
    VENV_PYTHON = VENV_DIR / "bin" / "python"
    VENV_PIP = VENV_DIR / "bin" / "pip"


def run(cmd, **kwargs):
    """Run a command and exit on failure."""
    print(f"  $ {' '.join(str(c) for c in cmd)}")
    result = subprocess.run(cmd, **kwargs)
    if result.returncode != 0:
        print(f"\n  ERROR: Command failed with exit code {result.returncode}")
        sys.exit(1)
    return result


def check_python():
    print("[1/6] Checking Python version...")
    ver = sys.version_info
    print(f"  Detected: Python {ver.major}.{ver.minor}.{ver.micro}")
    if ver.major != 3 or ver.minor < 10:
        print("  ERROR: Python 3.10+ required.")
        sys.exit(1)
    print("  OK")


def check_ffmpeg():
    print("\n[2/6] Checking ffmpeg...")
    if shutil.which("ffmpeg") is None:
        print("  ERROR: ffmpeg not found in PATH.")
        system = platform.system()
        if system == "Windows":
            print("  Install: winget install ffmpeg")
        elif system == "Darwin":
            print("  Install: brew install ffmpeg")
        else:
            print("  Install: sudo apt install ffmpeg  (or equivalent)")
        sys.exit(1)
    print("  OK")


def check_git():
    print("\n[3/6] Checking git...")
    if shutil.which("git") is None:
        print("  ERROR: git not found in PATH.")
        print("  Install: https://git-scm.com/downloads")
        sys.exit(1)
    print("  OK")


def create_venv():
    print("\n[4/6] Creating virtual environment...")
    if VENV_DIR.exists():
        print("  .venv exists, skipping.")
    else:
        run([sys.executable, "-m", "venv", str(VENV_DIR)])
        print("  OK")

    # Upgrade pip
    run([str(VENV_PIP), "install", "--upgrade", "pip", "setuptools", "wheel", "--quiet"])


def install_dependencies():
    print("\n[5/6] Installing dependencies...")

    # Force av to use pre-built wheel
    env = dict(os.environ, PIP_ONLY_BINARY="av")

    # Install whisperX from GitHub
    print("  Installing whisperX (this may take a few minutes)...")
    run([str(VENV_PIP), "install", "git+https://github.com/m-bain/whisperX.git", "--quiet"], env=env)
    print("  OK - whisperX installed")

    # Install remaining dependencies
    print("  Installing remaining packages...")
    run([str(VENV_PIP), "install", "resemblyzer", "ffmpeg-python", "--quiet"], env=env)
    run([str(VENV_PIP), "install", "setuptools<81", "--quiet"], env=env)
    run([str(VENV_PIP), "install", "python-dotenv", "opencv-python", "--quiet"], env=env)
    print("  OK")


def install_torch_cuda():
    print("\n[6/6] Installing PyTorch with CUDA support...")

    # Get current torch version
    result = subprocess.run(
        [str(VENV_PYTHON), "-c", "import torch; print(torch.__version__.split('+')[0])"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print("  ERROR: Could not detect torch version.")
        sys.exit(1)

    torch_ver = result.stdout.strip()
    print(f"  Detected torch version: {torch_ver}")

    # Check if CUDA is already available
    cuda_check = subprocess.run(
        [str(VENV_PYTHON), "-c", "import torch; print(torch.cuda.is_available())"],
        capture_output=True, text=True,
    )
    if cuda_check.stdout.strip() == "True":
        print("  CUDA already available, skipping reinstall.")
    else:
        # Uninstall CPU torch first
        subprocess.run([str(VENV_PIP), "uninstall", "torch", "torchaudio", "-y", "--quiet"],
                       capture_output=True)

        # Try CUDA versions in order
        cuda_versions = ["cu128", "cu124", "cu121"]
        installed = False
        for cuda in cuda_versions:
            print(f"  Trying {cuda}...")
            result = subprocess.run(
                [str(VENV_PIP), "install", f"torch=={torch_ver}", "torchaudio",
                 "--index-url", f"https://download.pytorch.org/whl/{cuda}",
                 "--no-cache-dir", "--quiet"],
                capture_output=True,
            )
            if result.returncode == 0:
                print(f"  OK - PyTorch with {cuda} installed")
                installed = True
                break

        if not installed:
            print("  WARNING: Could not install PyTorch with CUDA.")
            print("  Reinstalling CPU version...")
            run([str(VENV_PIP), "install", f"torch=={torch_ver}", "torchaudio", "--quiet"])
            print("  Running on CPU (slower transcription)")

    # Remove torchvision (causes NMS error with pyannote)
    subprocess.run([str(VENV_PIP), "uninstall", "torchvision", "-y", "--quiet"],
                   capture_output=True)


def copy_example_configs():
    """Copy example config files if real ones don't exist."""
    pairs = [
        ("app_config.example.json", "app_config.json"),
        (".env.example", ".env"),
        ("speaker_names.example.json", "speaker_names.json"),
    ]
    for src_name, dst_name in pairs:
        src = WORKSPACE / src_name
        dst = WORKSPACE / dst_name
        if not dst.exists() and src.exists():
            shutil.copy2(src, dst)
            print(f"  Created {dst_name} from {src_name}")


def verify():
    print("\n" + "=" * 50)
    print("  Verifying installation...")
    print("=" * 50)

    checks = [
        ("torch", "import torch; print('  torch:', torch.__version__); print('  CUDA:', torch.cuda.is_available()); print('  GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'N/A')"),
        ("numpy", "import numpy; print('  numpy:', numpy.__version__)"),
        ("whisperx", "import whisperx; print('  whisperx: OK')"),
        ("ffmpeg-python", "import ffmpeg; print('  ffmpeg-python: OK')"),
    ]

    for name, cmd in checks:
        result = subprocess.run([str(VENV_PYTHON), "-c", cmd], capture_output=True, text=True)
        if result.returncode == 0:
            print(result.stdout.rstrip())
        else:
            print(f"  {name}: FAILED")


def main():
    print()
    print("=" * 50)
    print("  Murmur - Installer")
    print("=" * 50)
    print()

    check_python()
    check_ffmpeg()
    check_git()
    create_venv()
    install_dependencies()
    install_torch_cuda()
    copy_example_configs()
    verify()

    print()
    print("=" * 50)
    print("  Installation complete!")
    print()
    print("  FIRST-TIME SETUP for speaker diarization:")
    print("  1. Go to: https://hf.co/pyannote/speaker-diarization-3.1")
    print("  2. Accept the terms")
    print("  3. Get token from: https://hf.co/settings/tokens")
    print("  4. Add your token to the .env file: HF_TOKEN=hf_yourtoken")
    print("  5. Run: python murmur.py transcribe <video>")
    print("     (models download ~1GB on first run, then fully offline)")
    print("=" * 50)
    print()


if __name__ == "__main__":
    main()
