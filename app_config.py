import json
import platform
import shutil
from pathlib import Path


CONFIG_PATH = Path(__file__).with_name("app_config.json")
WORKSPACE_ROOT = Path(__file__).resolve().parent

DEFAULT_CONFIG = {
    "output_dir": "",
    "gpu_profile": "auto",
    "paths": {
        "obsidian_base": "",
        "copied_video_dir": "",
        "rclone_exe": "rclone",
        "vlc_exe": "",
    },
    "upload": {
        "remote_root": "gdrive:Meetings",
    },
    "video_search_dirs": [
        "{workspace_root}",
    ],
    "rename_preview": {
        "fallback_duration_seconds": 5,
        "max_samples_per_speaker": 3,
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _find_vlc() -> str:
    """Try to find VLC on the system."""
    configured = ""
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            configured = data.get("paths", {}).get("vlc_exe", "")
        except (OSError, json.JSONDecodeError):
            pass

    if configured and Path(configured).is_file():
        return configured

    found = shutil.which("vlc")
    if found:
        return found

    system = platform.system()
    if system == "Darwin":
        mac_path = "/Applications/VLC.app/Contents/MacOS/VLC"
        if Path(mac_path).is_file():
            return mac_path
    elif system == "Windows":
        for prog_dir in ["C:/Program Files/VideoLAN/VLC", "C:/Program Files (x86)/VideoLAN/VLC"]:
            win_path = Path(prog_dir) / "vlc.exe"
            if win_path.is_file():
                return str(win_path)

    return "vlc"


def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            override = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(override, dict):
                config = _deep_merge(DEFAULT_CONFIG, override)
        except (OSError, json.JSONDecodeError):
            config = dict(DEFAULT_CONFIG)

    video_dirs = []
    for item in config.get("video_search_dirs", []):
        if isinstance(item, str):
            video_dirs.append(item.replace("{workspace_root}", str(WORKSPACE_ROOT)))
    config["video_search_dirs"] = video_dirs

    # Resolve VLC path if not explicitly set
    if not config["paths"].get("vlc_exe"):
        config["paths"]["vlc_exe"] = _find_vlc()

    return config
