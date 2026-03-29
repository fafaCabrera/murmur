"""
murmur.py - MUR: Memory. Understanding. Recall.
Cross-platform CLI entry point for meeting transcription.

Usage:
    python murmur.py transcribe <video> [--lang es] [--gpu-profile auto] [--output-dir ./out] [--no-upload] [--no-copy]
    python murmur.py rename <transcript.md> [Speaker_2=Name ...]
"""

import argparse
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from app_config import load_config


def cmd_transcribe(args):
    """Run the full transcription pipeline."""
    config = load_config()
    input_path = os.path.abspath(args.video)

    if not os.path.isfile(input_path):
        print(f"  File not found: {input_path}")
        sys.exit(1)

    # Determine output dir
    output_dir = args.output_dir
    if not output_dir:
        output_dir = config.get("output_dir", "")
    if not output_dir:
        # Legacy: fall back to obsidian_base if configured
        output_dir = config["paths"].get("obsidian_base", "")
    if not output_dir:
        output_dir = os.path.join(os.path.dirname(__file__), "output")

    gpu_profile = args.gpu_profile or config.get("gpu_profile", "auto")
    lang = args.lang or None
    run_started_at = datetime.now().isoformat()

    # Background video copy (optional)
    if not args.no_copy:
        copy_dest = config["paths"].get("copied_video_dir", "")
        if copy_dest and os.path.isdir(copy_dest):
            source_name = os.path.basename(input_path)
            dest_path = os.path.join(copy_dest, source_name)

            def _copy():
                try:
                    shutil.copy2(input_path, dest_path)
                    print(f"  Background copy complete: {dest_path}")
                except OSError as e:
                    print(f"  Background copy failed: {e}")

            copy_thread = threading.Thread(target=_copy, daemon=True)
            copy_thread.start()

    # Background upload (optional)
    upload_link = ""
    upload_link_holder = [None]  # mutable container for thread result

    if not args.no_upload:
        from upload import find_rclone
        if find_rclone() is not None:
            def _upload():
                from upload import upload_file
                link = upload_file(input_path)
                upload_link_holder[0] = link

            upload_thread = threading.Thread(target=_upload, daemon=True)
            upload_thread.start()

    # Set environment for transcribe.py subprocess compatibility
    os.environ["RUN_STARTED_AT"] = run_started_at

    # Import and run the pipeline directly
    from transcribe import main_pipeline
    out_path = main_pipeline(
        input_path=input_path,
        output_dir=output_dir,
        gpu_profile=gpu_profile,
        language=lang,
        source_link="",
    )

    # Update meeting link if upload finished
    if not args.no_upload and upload_link_holder[0]:
        from update_meeting_link import update_link
        source_name = os.path.basename(input_path)
        update_link(str(out_path), source_name, upload_link_holder[0])
        print(f"  Meeting link updated: {upload_link_holder[0]}")


def cmd_rename(args):
    """Run the speaker rename workflow."""
    rename_args = [sys.executable, str(Path(__file__).with_name("rename.py")), args.transcript]
    rename_args.extend(args.mappings)
    subprocess.run(rename_args, check=False)


def main():
    parser = argparse.ArgumentParser(
        prog="murmur",
        description="MUR — Memory. Understanding. Recall. Local meeting transcription with speaker identification.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # transcribe subcommand
    p_transcribe = subparsers.add_parser("transcribe", help="Transcribe a video/audio file")
    p_transcribe.add_argument("video", help="Path to the video or audio file")
    p_transcribe.add_argument("--lang", help="Force language code (e.g. es, en, fr)")
    p_transcribe.add_argument("--gpu-profile", choices=["auto", "high", "medium", "low", "cpu"],
                              help="GPU profile (default: auto)")
    p_transcribe.add_argument("--output-dir", help="Output directory for transcripts")
    p_transcribe.add_argument("--no-upload", action="store_true", help="Skip cloud upload")
    p_transcribe.add_argument("--no-copy", action="store_true", help="Skip background video copy")
    p_transcribe.set_defaults(func=cmd_transcribe)

    # rename subcommand
    p_rename = subparsers.add_parser("rename", help="Rename speakers in a transcript")
    p_rename.add_argument("transcript", help="Path to the transcript markdown file")
    p_rename.add_argument("mappings", nargs="*", help="Speaker mappings (e.g. Speaker_2=Leo)")
    p_rename.set_defaults(func=cmd_rename)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
