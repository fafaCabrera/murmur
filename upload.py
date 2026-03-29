"""
upload.py - Upload video files to cloud storage via rclone.
Returns a shareable link if successful, or None if rclone is unavailable.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from app_config import load_config


def find_rclone() -> Optional[str]:
    """Find rclone executable from config or PATH."""
    config = load_config()
    configured = config["paths"].get("rclone_exe", "rclone")

    if configured and configured != "rclone":
        path = Path(configured)
        if path.is_file():
            return str(path)

    found = shutil.which("rclone")
    return found


def upload_file(file_path: str, remote_root: Optional[str] = None,
                link_output_file: Optional[str] = None) -> Optional[str]:
    """Upload a file via rclone and return the share link, or None on failure."""
    rclone = find_rclone()
    if rclone is None:
        return None

    config = load_config()
    if remote_root is None:
        remote_root = config.get("upload", {}).get("remote_root", "gdrive:Meetings")

    source = Path(file_path)
    if not source.is_file():
        return None

    remote_path = f"{remote_root}/{source.stem}"

    try:
        subprocess.run(
            [rclone, "copy", str(source), remote_path,
             "--progress", "--stats=1s", "--stats-one-line", "--stats-unit=bits"],
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None

    # Get shareable link
    try:
        temp_link = Path(tempfile.gettempdir()) / f"murmur-rclone-link-{source.stem}.txt"
        with open(temp_link, "w") as f:
            subprocess.run(
                [rclone, "link", f"{remote_path}/{source.name}"],
                stdout=f, check=True,
            )
        link = temp_link.read_text(encoding="utf-8").strip()
        temp_link.unlink(missing_ok=True)
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None

    if link and link_output_file:
        Path(link_output_file).write_text(link, encoding="utf-8")

    return link if link else None
