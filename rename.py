"""
rename.py - Rename speakers in a transcription markdown file.
Usage:
    python rename.py "path/to/transcript.md"
    python rename.py "path/to/transcript.md" Speaker_2=Leo Speaker_3=Andrea
"""

import json
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from app_config import load_config, WORKSPACE_ROOT

SPEAKER_NAMES = WORKSPACE_ROOT / "speaker_names.json"
CONFIG = load_config()


def parse_timestamp_to_seconds(value: str) -> int:
    hours, minutes, seconds = [int(part) for part in value.split(":")]
    return hours * 3600 + minutes * 60 + seconds


def find_video_name(content: str) -> str:
    match = re.search(r'^\*\*Meeting:\*\* (?:\[([^\]]+)\]\([^)]+\)|(.+))\s*$', content, flags=re.MULTILINE)
    if not match:
        return ""
    return (match.group(1) or match.group(2) or "").strip()


def find_video_path(video_name: str) -> Optional[Path]:
    if not video_name:
        return None
    for base_dir in CONFIG.get("video_search_dirs", []):
        candidate = Path(base_dir) / video_name
        if candidate.exists():
            return candidate
    return None


def parse_transcript_entries(content: str) -> list:
    entries = []
    pattern = re.compile(r'^\[(\d{2}:\d{2}:\d{2})\] `?(.+?)`?:\s?(.*)$', flags=re.MULTILINE)
    matches = list(pattern.finditer(content))

    for index, match in enumerate(matches):
        start_seconds = parse_timestamp_to_seconds(match.group(1))
        next_start = (
            parse_timestamp_to_seconds(matches[index + 1].group(1))
            if index + 1 < len(matches) else None
        )
        entries.append({
            "timestamp": match.group(1),
            "speaker": match.group(2),
            "text": match.group(3).strip(),
            "start": start_seconds,
            "stop": next_start,
        })

    return entries


def start_preview_loop(video_path: Path, entries: list):
    if video_path is None or not entries:
        return None, None, None

    stop_file = Path(tempfile.gettempdir()) / f"murmur-preview-stop-{uuid.uuid4().hex}.flag"
    entries_file = Path(tempfile.gettempdir()) / f"murmur-preview-entries-{uuid.uuid4().hex}.json"
    entries_file.write_text(json.dumps(entries), encoding="utf-8")

    process = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).with_name("play_preview_loop.py")),
            str(video_path),
            str(entries_file),
            str(stop_file),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return process, stop_file, entries_file


def stop_preview_loop(process, stop_file: Optional[Path], entries_file: Optional[Path]) -> None:
    if stop_file is not None:
        stop_file.write_text("stop", encoding="utf-8")
    if process is not None:
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.terminate()

    for path in [stop_file, entries_file]:
        if path is not None and path.exists():
            path.unlink(missing_ok=True)


def find_speakers(content: str) -> list:
    matches = re.findall(r'^\[\d{2}:\d{2}:\d{2}\] `?(.+?)`?:', content, flags=re.MULTILINE)
    return sorted(set(matches))


def replace_speaker_name(content: str, old_name: str, new_name: str) -> str:
    content = re.sub(
        rf'(^\[\d{{2}}:\d{{2}}:\d{{2}}\] )`?{re.escape(old_name)}`?:',
        rf'\1`{new_name}`:',
        content,
        flags=re.MULTILINE,
    )
    content = content.replace(f"`{old_name}`", f"`{new_name}`")
    content = content.replace(old_name, new_name)
    return content


def remove_unknown_speakers_notice(content: str) -> str:
    return re.sub(
        r'\n?\*\*Unknown speakers found, please run the following to rename:\*\*\n```[\s\S]*?```\n?',
        '\n',
        content,
        count=1,
    )


def load_speaker_names() -> dict:
    if SPEAKER_NAMES.exists():
        return json.loads(SPEAKER_NAMES.read_text(encoding="utf-8"))
    return {}


def save_speaker_names(names: dict) -> None:
    SPEAKER_NAMES.write_text(json.dumps(names, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage:")
        print('  python rename.py "transcript.md"                        (interactive)')
        print('  python rename.py "transcript.md" Speaker_2=Leo          (batch)')
        print('  python rename.py "transcript.md" Speaker_2=Leo Speaker_3=Andrea')
        sys.exit(1)

    md_path = Path(sys.argv[1])
    if not md_path.exists():
        print(f"  File not found: {md_path}")
        sys.exit(1)

    original_content = md_path.read_text(encoding="utf-8")
    content = original_content
    aliases = load_speaker_names()
    transcript_entries = parse_transcript_entries(content)
    video_path = find_video_path(find_video_name(content))

    speakers = find_speakers(content)
    print(f"\n  Speakers found: {', '.join(speakers)}\n")

    batch_renames = {}
    for arg in sys.argv[2:]:
        if "=" in arg:
            old, new = arg.split("=", 1)
            batch_renames[old.strip()] = new.strip()

    if batch_renames:
        for old_name, new_name in batch_renames.items():
            if old_name in speakers:
                content = replace_speaker_name(content, old_name, new_name)
                aliases[old_name] = new_name
                print(f"  Renamed {old_name} -> {new_name}")
            else:
                print(f"  Warning: {old_name} not found in file")
    else:
        unnamed = [speaker for speaker in speakers if speaker.startswith("Speaker_")]
        if not unnamed:
            cleaned_content = remove_unknown_speakers_notice(content)
            if cleaned_content != original_content:
                md_path.write_text(cleaned_content, encoding="utf-8")
                print(f"  Cleaned rename notice: {md_path}")
            print("  No unnamed speakers (Speaker_N) found.")
            sys.exit(0)

        if video_path is None:
            print("  Warning: video preview unavailable because the video file was not found in configured search paths.")

        max_samples = int(CONFIG["rename_preview"].get("max_samples_per_speaker", 3))
        for speaker in unnamed:
            entries = [entry for entry in transcript_entries if entry["speaker"] == speaker]
            preview_entries = entries[:max_samples]

            for entry in preview_entries:
                preview = entry["text"][:80] + "..." if len(entry["text"]) > 80 else entry["text"]
                print(f'  {speaker} [{entry["timestamp"]}]: "{preview}"')

            preview_process = None
            stop_file = None
            entries_file = None
            if video_path is not None and preview_entries:
                preview_process, stop_file, entries_file = start_preview_loop(video_path, preview_entries)

            try:
                new_name = input(f"  Rename {speaker}: ").strip()
            finally:
                stop_preview_loop(preview_process, stop_file, entries_file)

            if new_name:
                content = replace_speaker_name(content, speaker, new_name)
                aliases[speaker] = new_name
                print(f"  Renamed {speaker} -> {new_name}")
            print()

    content = remove_unknown_speakers_notice(content)
    md_path.write_text(content, encoding="utf-8")
    save_speaker_names(aliases)
    print(f"  Saved: {md_path}")
    print(f"  Names saved: {SPEAKER_NAMES}")


if __name__ == "__main__":
    main()
