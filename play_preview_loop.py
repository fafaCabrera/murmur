import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from app_config import load_config


def main() -> int:
    if len(sys.argv) != 4:
        return 1

    video_path = Path(sys.argv[1])
    entries_path = Path(sys.argv[2])
    stop_flag = Path(sys.argv[3])
    config = load_config()
    vlc_exe = config["paths"].get("vlc_exe", "vlc")
    vlc_path = Path(vlc_exe) if vlc_exe else None
    fallback_duration = int(config["rename_preview"].get("fallback_duration_seconds", 5))

    if not video_path.exists() or not entries_path.exists():
        return 1
    if vlc_path is None or (not vlc_path.is_file() and shutil.which(str(vlc_path)) is None):
        return 1

    try:
        entries = json.loads(entries_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 1

    while not stop_flag.exists():
        for entry in entries:
            if stop_flag.exists():
                break

            start_time = int(entry["start"])
            stop_time = entry.get("stop")
            if not isinstance(stop_time, int) or stop_time <= start_time:
                stop_time = start_time + fallback_duration

            subprocess.run(
                [
                    str(vlc_path),
                    str(video_path),
                    f"--start-time={start_time}",
                    f"--stop-time={stop_time}",
                    "--play-and-exit",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            time.sleep(0.2)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
