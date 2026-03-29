"""
transcribe.py - Local meeting transcription with speaker diarization and voice fingerprinting.
Uses pyannote's own speaker embeddings for cross-meeting identification.
"""

import os
import sys
import re
import json
import logging
import shutil
import warnings
import uuid

# Suppress all noisy warnings before any imports
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)
os.environ["PYTHONWARNINGS"] = "ignore"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

import cv2
import ffmpeg
import torch
import numpy as np
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple
from dotenv import load_dotenv

import whisperx
from whisperx.diarize import DiarizationPipeline
from scipy.spatial.distance import cosine
from app_config import load_config, WORKSPACE_ROOT

load_dotenv()
CONFIG = load_config()

# =========================
# LOGGING
# =========================
logging.basicConfig(level=logging.INFO, format="%(message)s",
                    handlers=[logging.StreamHandler(sys.stdout)])
for _ln in ["whisperx", "pyannote", "speechbrain", "lightning",
            "lightning.pytorch", "pytorch_lightning", "torch",
            "pyannote.audio", "huggingface_hub"]:
    logging.getLogger(_ln).setLevel(logging.ERROR)

log = logging.getLogger(__name__)
def info(msg):  log.info(f"  {msg}")
def step(msg):  log.info(f"\n{'='*50}\n  {msg}\n{'='*50}")
def ok(msg):    log.info(f"  ✓ {msg}")
def warn(msg):  log.warning(f"  ⚠ {msg}")
def err(msg):   log.error(f"  ✗ {msg}")

# =========================
# GPU PROFILES
# =========================
GPU_PROFILES = {
    "high":   {"device": "cuda", "compute_type": "float16", "model_size": "large-v3",  "batch_size": 24},
    "medium": {"device": "cuda", "compute_type": "float16", "model_size": "large-v2",  "batch_size": 16},
    "low":    {"device": "cuda", "compute_type": "int8",    "model_size": "medium",    "batch_size": 8},
    "cpu":    {"device": "cpu",  "compute_type": "int8",    "model_size": "small",     "batch_size": 4},
}

PROFILE_FALLBACK_ORDER = ["high", "medium", "low", "cpu"]


def detect_gpu_profile() -> str:
    """Auto-detect the best GPU profile based on available VRAM."""
    if not torch.cuda.is_available():
        return "cpu"
    vram_gb = torch.cuda.get_device_properties(0).total_memory / 1e9
    if vram_gb >= 16:
        return "medium"
    if vram_gb >= 8:
        return "low"
    return "cpu"


def resolve_profile(profile_name: str) -> dict:
    """Resolve a profile name to its settings."""
    if profile_name == "auto":
        profile_name = detect_gpu_profile()
    if profile_name not in GPU_PROFILES:
        warn(f"Unknown GPU profile '{profile_name}', falling back to auto")
        profile_name = detect_gpu_profile()
    return dict(GPU_PROFILES[profile_name])


def get_fallback_profiles(profile_name: str) -> list:
    """Get list of profiles to try, starting from the given one and going down."""
    if profile_name == "auto":
        profile_name = detect_gpu_profile()
    try:
        idx = PROFILE_FALLBACK_ORDER.index(profile_name)
    except ValueError:
        idx = 0
    return PROFILE_FALLBACK_ORDER[idx:]


# =========================
# CONFIG (non-GPU)
# =========================
VOICE_DB        = WORKSPACE_ROOT / "voiceprints"
SPEAKER_NAMES   = WORKSPACE_ROOT / "speaker_names.json"
SIMILARITY_THRESHOLD = 0.70  # cosine similarity (1.0 = identical)
MERGE_GAP_SEC   = 1.5
MIN_SPEAKERS    = 2
MAX_SPEAKERS    = 10
VISIBLE_FACE_SPEAKER_BUFFER = 3
DIARIZE_MODEL   = "pyannote/speaker-diarization-3.1"
TEMP_DIR        = WORKSPACE_ROOT / "temp"
SAMPLE_RATE     = 16000

HF_TOKEN = os.environ.get("HF_TOKEN", "")

LANG_CODES = {
    "es": "es", "en": "en", "fr": "fr", "de": "de",
    "it": "it", "pt": "pt", "nl": "nl", "pl": "pl",
    "ru": "ru", "zh": "zh", "ja": "ja", "ko": "ko",
}

# =========================
# FACE DETECTION (participant count)
# =========================
def count_faces_in_video(video_path: str, temp_dir: Path) -> int:
    """Extract frames from the video and count visible faces as a soft hint."""
    step("Detecting participants from video")

    try:
        probe = ffmpeg.probe(video_path)
        duration = float(probe["format"]["duration"])
    except Exception:
        warn("Could not probe video duration")
        return 0

    timestamps = [duration * p for p in [0.15, 0.30, 0.50, 0.70, 0.85]]
    frame_paths = []
    for i, ts in enumerate(timestamps):
        fp = temp_dir / f"frame_{i}.jpg"
        try:
            (ffmpeg.input(video_path, ss=ts)
             .output(str(fp), vframes=1, q=2)
             .overwrite_output()
             .run(quiet=True))
            frame_paths.append(fp)
        except Exception:
            continue

    if not frame_paths:
        warn("Could not extract frames")
        return 0

    face_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )

    max_faces = 0
    for fp in frame_paths:
        img = cv2.imread(str(fp))
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)

        for scale in [1.05, 1.1, 1.15, 1.2]:
            faces = face_cascade.detectMultiScale(
                gray, scaleFactor=scale, minNeighbors=3, minSize=(20, 20)
            )
            n = len(faces) if isinstance(faces, np.ndarray) else 0
            max_faces = max(max_faces, n)

    for fp in frame_paths:
        if fp.exists():
            fp.unlink()

    if max_faces > 0:
        ok(f"Detected {max_faces} face(s) in video frames")
    else:
        warn("No faces detected; continuing without visual hint")

    return max_faces

def estimate_speaker_bounds(visible_faces: int) -> Tuple[int, int]:
    """Visible faces are only a hint; audio diarization remains authoritative."""
    min_speakers = MIN_SPEAKERS
    max_speakers = MAX_SPEAKERS

    if visible_faces > 0:
        max_speakers = min(
            MAX_SPEAKERS,
            max(min_speakers + 1, visible_faces + VISIBLE_FACE_SPEAKER_BUFFER),
        )

    return min_speakers, max_speakers

# =========================
# SPEAKER NAME ALIASES
# =========================
def load_speaker_names() -> dict:
    if SPEAKER_NAMES.exists():
        return json.loads(SPEAKER_NAMES.read_text(encoding="utf-8"))
    return {}

def save_speaker_names(names: dict) -> None:
    SPEAKER_NAMES.write_text(json.dumps(names, indent=2, ensure_ascii=False), encoding="utf-8")

def get_display_name(internal_name: str, aliases: dict) -> str:
    return aliases.get(internal_name, internal_name)

# =========================
# UTILS
# =========================
def format_time(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"

def probe_media_duration(path: str) -> float:
    try:
        probe = ffmpeg.probe(path)
        return float(probe["format"]["duration"])
    except Exception:
        return 0.0

def format_elapsed_time(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []

    if hours:
        parts.append(f"{hours} hour" + ("s" if hours != 1 else ""))
    if minutes:
        parts.append(f"{minutes} minute" + ("s" if minutes != 1 else ""))
    if secs or not parts:
        parts.append(f"{secs} second" + ("s" if secs != 1 else ""))

    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return f"{parts[0]}, {parts[1]} and {parts[2]}"

def parse_run_started_at(value: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None

def read_link_file(path: str) -> str:
    if not path:
        return ""
    link_path = Path(path)
    if not link_path.exists():
        return ""
    try:
        return link_path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""

def create_temp_run_dir() -> Path:
    TEMP_DIR.mkdir(exist_ok=True)
    run_dir = TEMP_DIR / f"run_{uuid.uuid4().hex[:8]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir

def speaker_is_character(speaker_name: str) -> bool:
    return "#char" in speaker_name

def clean_speaker_name(speaker_name: str) -> str:
    return speaker_name.replace("#char", "").strip()

def display_speaker_label(speaker_name: str) -> str:
    base_name = clean_speaker_name(speaker_name)
    if speaker_is_character(speaker_name):
        return f"(gameplay 🎮) {base_name}"
    return base_name

def format_segment_line(seg: dict) -> Optional[str]:
    speaker = seg.get("speaker_name", "Unknown")
    text = seg["text"].strip()
    time = format_time(seg["start"])

    if not text:
        return None

    if speaker_is_character(speaker):
        escaped_text = text.strip('"')
        return f'[{"%s" % time}] *`{display_speaker_label(speaker)}`: "{escaped_text}"*'

    return f"[{time}] `{display_speaker_label(speaker)}`: {text}"

def format_source_line(source_file: str, source_link: str) -> str:
    source_name = Path(source_file).name
    if source_link:
        return f"**Meeting:** [{source_name}]({source_link}) "
    return f"**Meeting:** {source_name}"

def get_output_path(original_path: str, output_dir: str) -> Path:
    now = datetime.now()
    folder = f"{now.year}-{now.month:02d}"
    target = Path(output_dir) / folder
    target.mkdir(parents=True, exist_ok=True)
    return target / f"{Path(original_path).stem}.md"

def get_header_speakers(segments: list) -> list:
    labels = set()
    for seg in segments:
        speaker_name = seg.get("speaker_name", "UNKNOWN")
        if speaker_is_character(speaker_name):
            continue
        if speaker_name.startswith("Speaker_"):
            labels.add("UNKNOWN")
        else:
            labels.add(display_speaker_label(speaker_name))
    return sorted(labels)

def detect_language_from_filename(path: str) -> Optional[str]:
    stem = Path(path).stem.lower()
    for code in LANG_CODES:
        if re.search(rf'[_\-\.\[\(]{code}[\]\)_\-\.\s]?$', stem):
            return LANG_CODES[code]
    return None

# =========================
# AUDIO EXTRACTION
# =========================
def extract_audio(video_path: str, out_path: Path) -> None:
    step("Extracting audio")
    (ffmpeg.input(video_path)
     .output(str(out_path), acodec='pcm_s16le', ac=1, ar='16000')
     .overwrite_output()
     .run(quiet=True))
    ok(f"Audio saved → {out_path}")

# =========================
# TRANSCRIPTION
# =========================
def transcribe(audio_path: Path, language: Optional[str], profile: dict) -> dict:
    device = profile["device"]
    compute_type = profile["compute_type"]
    model_size = profile["model_size"]
    batch_size = profile["batch_size"]

    step("Loading Whisper model")
    info(f"Model: {model_size} | Device: {device} | Compute: {compute_type}")

    model = whisperx.load_model(model_size, device,
                                 compute_type=compute_type, language=language)
    audio = whisperx.load_audio(str(audio_path))

    info("Transcribing...")
    result = model.transcribe(audio, batch_size=batch_size)
    detected_lang = result.get("language", "unknown")
    ok(f"Language: {detected_lang}")

    info("Aligning timestamps...")
    model_a, metadata = whisperx.load_align_model(
        language_code=detected_lang, device=device)
    result = whisperx.align(result["segments"], model_a, metadata, audio,
                            device, return_char_alignments=False)

    del model, model_a
    if device == "cuda":
        torch.cuda.empty_cache()

    return result, audio

# =========================
# DIARIZATION + SPEAKER ID
# =========================
def diarize_and_identify(audio, audio_path: Path, visible_faces: int,
                         segments: list, device: str) -> list:
    """Diarize speakers and identify them using pyannote's own embeddings."""
    step("Diarizing speakers")

    kwargs = {"device": device, "model_name": DIARIZE_MODEL}
    if HF_TOKEN:
        kwargs["token"] = HF_TOKEN
    diarize_model = DiarizationPipeline(**kwargs)

    min_speakers, max_speakers = estimate_speaker_bounds(visible_faces)
    if visible_faces > 0:
        info(f"Visible faces hint: {visible_faces}")
    info(f"Speaker search range: {min_speakers}-{max_speakers}")
    result = diarize_model(
        audio,
        min_speakers=min_speakers,
        max_speakers=max_speakers,
        return_embeddings=True,
    )

    if isinstance(result, tuple):
        diarize_segments, speaker_embeddings = result
    else:
        diarize_segments = result
        speaker_embeddings = None

    ok("Diarization complete")

    aligned_result = whisperx.assign_word_speakers(diarize_segments, {"segments": segments})
    segments = aligned_result["segments"]

    unique_speakers = sorted({seg["speaker"] for seg in segments if "speaker" in seg})
    info(f"Found {len(unique_speakers)} speaker(s): {unique_speakers}")

    # --- Voice fingerprint matching using pyannote embeddings ---
    step("Identifying speakers via voice fingerprints")
    db = load_voiceprints()
    existing_db = dict(db)
    info(f"Loaded {len(existing_db)} voiceprint(s) from {VOICE_DB}/")
    speaker_map = {}

    for spk in unique_speakers:
        emb = None
        if speaker_embeddings and spk in speaker_embeddings:
            emb = np.array(speaker_embeddings[spk])
            if emb.ndim == 2:
                emb = emb.mean(axis=0)

        if emb is not None and len(existing_db) > 0:
            match, score = identify_speaker(emb, existing_db)
            if match is not None:
                similarity = 1.0 - score
                ok(f"{spk} → {match} (similarity: {similarity:.2f})")
                speaker_map[spk] = match
                continue

        name = next_speaker_name(db, speaker_map.values())
        if emb is not None:
            save_voiceprint(name, emb)
            db[name] = emb
        warn(f"{spk} → new voice → {name}")
        speaker_map[spk] = name

    aliases = load_speaker_names()
    for seg in segments:
        spk = seg.get("speaker", "UNKNOWN")
        internal = speaker_map.get(spk, spk)
        seg["speaker_name"] = get_display_name(internal, aliases)

    return segments

# =========================
# VOICEPRINT DB
# =========================
def load_voiceprints() -> dict:
    VOICE_DB.mkdir(parents=True, exist_ok=True)
    db = {}
    for f in VOICE_DB.glob("*.npy"):
        db[f.stem] = np.load(str(f))
    return db

def save_voiceprint(name: str, embedding: np.ndarray) -> None:
    np.save(str(VOICE_DB / f"{name}.npy"), embedding)
    ok(f"Saved voiceprint: {name}")

def next_speaker_name(db: dict, reserved_names) -> str:
    used_names = set(db) | set(reserved_names)
    next_index = 1
    while f"Speaker_{next_index}" in used_names:
        next_index += 1
    return f"Speaker_{next_index}"

def identify_speaker(embedding: np.ndarray, db: dict) -> tuple:
    best_match = None
    best_score = 1.0
    for name, ref_emb in db.items():
        if embedding.shape != ref_emb.shape:
            continue
        dist = cosine(embedding, ref_emb)
        if dist < best_score:
            best_score = dist
            best_match = name
    threshold = 1.0 - SIMILARITY_THRESHOLD
    if best_match and best_score < threshold:
        return best_match, best_score
    return None, best_score

# =========================
# MERGE FRAGMENTS
# =========================
def merge_segments(segments: list) -> list:
    if not segments:
        return segments

    merged = [segments[0].copy()]
    for seg in segments[1:]:
        prev = merged[-1]
        same = seg.get("speaker_name") == prev.get("speaker_name")
        close = (seg["start"] - prev["end"]) <= MERGE_GAP_SEC
        if same and close:
            prev["end"] = seg["end"]
            prev["text"] = prev["text"].rstrip() + " " + seg["text"].lstrip()
        else:
            merged.append(seg.copy())

    ok(f"Merged {len(segments)} → {len(merged)} segments")
    return merged

# =========================
# MARKDOWN OUTPUT
# =========================
def format_markdown(
    segments: list,
    source_file: str,
    source_link: str,
    duration_seconds: float,
    transcribed_in_seconds: float,
    out_path: Path,
) -> str:
    finished_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    speakers = get_header_speakers(segments)
    unknown_speakers = find_unknown_speakers(segments)

    lines = [
        "",
        "---",
        format_source_line(source_file, source_link),
        f"**Duration**: {format_elapsed_time(duration_seconds)}",
        f"**Speakers:** {', '.join(speakers)}",
        f"**Transcribed in:** {format_elapsed_time(transcribed_in_seconds)} on {finished_at}",
        f"**Tags:** #meeting ",
    ]

    if unknown_speakers:
        lines.extend([
            "**Unknown speakers found, please run the following to rename:**",
            "```",
            f'python murmur.py rename "{out_path}"',
            "```",
            "",
        ])
    else:
        lines.append("")

    lines.extend([
        "---",
        "",
    ])

    for seg in segments:
        line = format_segment_line(seg)
        if line:
            lines.append(line)

    return "\n".join(lines)

def find_unknown_speakers(segments: list) -> list:
    return sorted({
        seg.get("speaker_name", "")
        for seg in segments
        if seg.get("speaker_name", "").startswith("Speaker_")
    })

# =========================
# SAVE OUTPUT
# =========================
def save_transcript(md_text: str, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md_text, encoding="utf-8")
    ok(f"Saved → {out_path}")
    return out_path

# =========================
# MAIN PIPELINE
# =========================
def main_pipeline(
    input_path: str,
    output_dir: str = "",
    gpu_profile: str = "auto",
    language: Optional[str] = None,
    source_link: str = "",
) -> Path:
    """Run the full transcription pipeline. Returns the output file path."""
    if not output_dir:
        output_dir = str(WORKSPACE_ROOT / "output")

    run_started_at = parse_run_started_at(os.environ.get("RUN_STARTED_AT", ""))

    # Resolve GPU profile with fallback
    profile_name = gpu_profile
    if profile_name == "auto":
        profile_name = detect_gpu_profile()
    profile = resolve_profile(profile_name)
    device = profile["device"]

    if device == "cuda":
        gpu_name = torch.cuda.get_device_name(0)
        vram_gb = torch.cuda.get_device_properties(0).total_memory / 1e9
        ok(f"GPU: {gpu_name} ({vram_gb:.1f} GB VRAM)")
        ok(f"GPU profile: {profile_name}")
    else:
        warn("CUDA not available — running on CPU (slow)")

    if language is None:
        language = detect_language_from_filename(input_path)
    if language:
        ok(f"Language: {language}")
    else:
        info("Language not specified — will auto-detect")

    temp_run_dir = create_temp_run_dir()
    temp_wav = temp_run_dir / f"audio_{uuid.uuid4().hex[:8]}.wav"
    media_duration_seconds = probe_media_duration(input_path)

    try:
        # 1. Detect participants
        visible_faces = count_faces_in_video(input_path, temp_run_dir)

        # 2. Extract audio
        extract_audio(input_path, temp_wav)

        # 3. Transcribe + align (with fallback to simpler profiles)
        result = None
        audio = None
        fallback_profiles = get_fallback_profiles(profile_name)
        for fallback in fallback_profiles:
            try:
                p = resolve_profile(fallback)
                result, audio = transcribe(temp_wav, language, p)
                device = p["device"]
                break
            except Exception as e:
                if fallback == fallback_profiles[-1]:
                    raise
                warn(f"Profile '{fallback}' failed ({e}), trying next...")

        # 4. Diarize + identify speakers
        segments = diarize_and_identify(audio, temp_wav, visible_faces,
                                         result["segments"], device)

        # 5. Post-process
        step("Post-processing")
        segments = merge_segments(segments)

        # 6. Format + save
        info("Generating Markdown...")
        out_path = get_output_path(input_path, output_dir)
        source_link_file = os.environ.get("SOURCE_LINK_FILE", "").strip()
        if not source_link:
            source_link = read_link_file(source_link_file)
        transcribed_in_seconds = (
            (datetime.now(run_started_at.tzinfo) - run_started_at).total_seconds()
            if run_started_at is not None else 0.0
        )
        md_text = format_markdown(
            segments, input_path, source_link,
            media_duration_seconds, transcribed_in_seconds, out_path,
        )

        step("Saving output")
        out_path = save_transcript(md_text, out_path)

        # 7. Cleanup
        if temp_run_dir.exists():
            shutil.rmtree(temp_run_dir, ignore_errors=True)
            ok("Temp files removed")

        step("Done!")
        ok(f"Output: {out_path}")
        if find_unknown_speakers(segments):
            warn("Unknown speakers found. See the Markdown header for the rename command.")

        return out_path

    except KeyboardInterrupt:
        warn("Interrupted by user")
        if temp_run_dir.exists():
            shutil.rmtree(temp_run_dir, ignore_errors=True)
        sys.exit(0)
    except Exception as e:
        err(f"Fatal error: {e}")
        if temp_run_dir.exists():
            shutil.rmtree(temp_run_dir, ignore_errors=True)
        raise


def main():
    if len(sys.argv) < 2:
        err("Usage: python transcribe.py <video_or_audio_file>")
        sys.exit(1)

    input_path = sys.argv[1]
    if not os.path.isfile(input_path):
        err(f"File not found: {input_path}")
        sys.exit(1)

    source_link = os.environ.get("SOURCE_LINK", "").strip()
    output_dir = CONFIG.get("output_dir", "") or CONFIG["paths"].get("obsidian_base", "")
    gpu_profile = CONFIG.get("gpu_profile", "auto")

    main_pipeline(
        input_path=input_path,
        output_dir=output_dir,
        gpu_profile=gpu_profile,
        source_link=source_link,
    )


if __name__ == "__main__":
    main()
