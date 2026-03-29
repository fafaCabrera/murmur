# Murmur

**MUR — Memory. Understanding. Recall.**

Local meeting transcription with speaker diarization and cross-meeting voice identification. Transcribe video/audio files, automatically identify who said what, and store structured conversation records as Markdown.

## Features

- **Whisper transcription** — accurate speech-to-text using WhisperX (large-v2/v3, medium, or small models)
- **Speaker diarization** — identifies different speakers using pyannote.audio
- **Voice fingerprinting** — recognizes returning speakers across meetings via stored voiceprints
- **Face detection** — uses video frames to estimate participant count for better diarization
- **GPU profiles** — auto-detects hardware and selects the best model configuration, with fallback
- **Markdown output** — clean, timestamped transcripts with speaker labels
- **Speaker renaming** — interactive or batch workflow with optional VLC video preview
- **Cloud upload** — optional upload to Google Drive via rclone
- **Cross-platform** — works on Windows, macOS, and Linux

## Requirements

- **Python 3.10+**
- **ffmpeg** in PATH
- **git** in PATH
- **CUDA GPU** recommended (works on CPU but much slower)

## Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/your-username/murmur.git
cd murmur

# 2. Run the installer
python install.py

# 3. Activate the virtual environment
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# 4. Set up your HuggingFace token (first time only)
#    - Accept terms at: https://hf.co/pyannote/speaker-diarization-3.1
#    - Get token at: https://hf.co/settings/tokens
#    - Add to .env file: HF_TOKEN=hf_yourtoken

# 5. Transcribe a meeting
python murmur.py transcribe "meeting.mkv"
```

## Usage

### Transcribe

```bash
# Basic transcription (auto-detects language and GPU)
python murmur.py transcribe "meeting.mkv"

# Force language
python murmur.py transcribe "reunion.mkv" --lang es

# Choose GPU profile
python murmur.py transcribe "meeting.mp4" --gpu-profile low

# Custom output directory
python murmur.py transcribe "meeting.mkv" --output-dir ./transcripts

# Skip cloud upload and video copy
python murmur.py transcribe "meeting.mkv" --no-upload --no-copy
```

Language can also be hinted via filename: `meeting_es.mkv`, `standup-en.mp4`, etc.

### Rename Speakers

After transcription, unknown speakers appear as `Speaker_1`, `Speaker_2`, etc. Rename them:

```bash
# Interactive mode (with optional VLC video preview)
python murmur.py rename "output/2026-03/meeting.md"

# Batch mode
python murmur.py rename "output/2026-03/meeting.md" Speaker_2=Leo Speaker_3=Andrea
```

Speaker names are saved in `speaker_names.json` and applied automatically in future transcriptions.

## GPU Profiles

| Profile  | Device | Model     | Compute  | Batch | Best for                     |
|----------|--------|-----------|----------|-------|------------------------------|
| `high`   | CUDA   | large-v3  | float16  | 24    | High-end GPUs (24+ GB VRAM)  |
| `medium` | CUDA   | large-v2  | float16  | 16    | RTX 4090, 3090 (16+ GB VRAM) |
| `low`    | CUDA   | medium    | int8     | 8     | GPUs with 8+ GB VRAM         |
| `cpu`    | CPU    | small     | int8     | 4     | No GPU available             |
| `auto`   | —      | —         | —        | —     | Auto-detect based on VRAM    |

The `auto` profile (default) detects your GPU and picks the best option. If a profile fails to load, Murmur automatically falls back to the next lower profile.

## Configuration

Copy `app_config.example.json` to `app_config.json` and customize:

```json
{
  "output_dir": "~/Documents/Murmur/output",
  "gpu_profile": "auto",
  "paths": {
    "vlc_exe": "vlc",
    "rclone_exe": "rclone",
    "copied_video_dir": ""
  },
  "upload": {
    "remote_root": "gdrive:Meetings"
  },
  "video_search_dirs": [
    "{workspace_root}"
  ],
  "rename_preview": {
    "fallback_duration_seconds": 5,
    "max_samples_per_speaker": 3
  }
}
```

| Key | Description |
|-----|-------------|
| `output_dir` | Where transcripts are saved. Default: `./output/` |
| `gpu_profile` | Default GPU profile (`auto`, `high`, `medium`, `low`, `cpu`) |
| `paths.obsidian_base` | Legacy: Obsidian vault path (used if `output_dir` is empty) |
| `paths.vlc_exe` | Path to VLC (auto-detected if empty) |
| `paths.rclone_exe` | Path to rclone binary (or just `rclone` if on PATH) |
| `paths.copied_video_dir` | Copy source video here after transcription (empty = disabled) |
| `upload.remote_root` | rclone remote destination for uploads |
| `video_search_dirs` | Where to look for video files during rename preview |

## Optional: Cloud Upload

If you have [rclone](https://rclone.org/) installed and configured:

1. Install rclone and configure a remote (e.g., `gdrive:`)
2. Set `upload.remote_root` in `app_config.json` (e.g., `gdrive:Meetings`)
3. Run without `--no-upload` — the video uploads in the background while transcription runs

## Optional: VLC Preview for Rename

During interactive speaker renaming, Murmur can play video snippets in VLC to help identify speakers:

1. Install [VLC](https://www.videolan.org/)
2. Ensure `vlc` is on your PATH (or set `paths.vlc_exe` in config)
3. Run `python murmur.py rename "transcript.md"` — VLC will play clips of each speaker

## Project Structure

```
murmur/
├── murmur.py              # Main CLI entry point
├── transcribe.py          # Core transcription + diarization pipeline
├── rename.py              # Speaker renaming workflow
├── upload.py              # Cloud upload via rclone
├── update_meeting_link.py # Update meeting URLs in transcripts
├── play_preview_loop.py   # VLC preview automation for rename
├── app_config.py          # Configuration loader
├── print_config_value.py  # Config value getter utility
├── install.py             # Cross-platform installer
├── requirements.txt       # Python dependencies
├── .env.example           # Template for HuggingFace token
├── app_config.example.json # Template for configuration
├── speaker_names.example.json # Template for speaker aliases
├── run.bat                # Windows convenience wrapper
├── rename.bat             # Windows convenience wrapper
└── upload.bat             # Windows convenience wrapper
```

## How It Works

1. **Face detection** — extracts video frames and counts visible faces to hint at speaker count
2. **Audio extraction** — converts video to 16kHz mono WAV via ffmpeg
3. **Transcription** — WhisperX transcribes and aligns timestamps to word level
4. **Diarization** — pyannote.audio identifies speaker segments and extracts embeddings
5. **Voice matching** — compares embeddings against stored voiceprints (cosine similarity >= 0.70)
6. **Post-processing** — merges consecutive segments from the same speaker
7. **Output** — generates timestamped Markdown with speaker labels

## License

MIT
