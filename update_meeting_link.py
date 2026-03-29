import re
import sys
from pathlib import Path


def update_link(md_file: str, source_name: str, source_link: str) -> bool:
    """Update the meeting link in a transcript markdown file. Returns True if changed."""
    md_path = Path(md_file)
    if not md_path.exists():
        return False

    content = md_path.read_text(encoding="utf-8")
    meeting_line = f"**Meeting:** [{source_name}]({source_link}) "
    updated = re.sub(r"^\*\*Meeting:\*\*.*$", meeting_line, content, count=1, flags=re.MULTILINE)

    if updated != content:
        md_path.write_text(updated, encoding="utf-8")
        return True
    return False


def main() -> int:
    if len(sys.argv) != 4:
        print('Usage: update_meeting_link.py "transcript.md" "source.mkv" "https://..."')
        return 1

    md_path = Path(sys.argv[1])
    source_name = sys.argv[2]
    source_link = sys.argv[3]

    if not md_path.exists():
        print(f"Markdown file not found: {md_path}")
        return 1

    update_link(str(md_path), source_name, source_link)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
