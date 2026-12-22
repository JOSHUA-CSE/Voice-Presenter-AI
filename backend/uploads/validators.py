from dataclasses import dataclass
import hashlib
import json
import logging
import math
import mimetypes
import os
from pathlib import Path
import shutil
import subprocess
import uuid

from django.conf import settings
from rest_framework.exceptions import ValidationError

from storage.backends import StorageError, get_storage_backend

logger = logging.getLogger(__name__)

MIN_DURATION_SECONDS = 1.0

BLOCKED_NON_MEDIA_EXTENSIONS = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".xml",
    ".html",
    ".htm",
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".py",
    ".rb",
    ".go",
    ".java",
    ".c",
    ".cpp",
    ".exe",
    ".dll",
    ".msi",
    ".bat",
    ".cmd",
    ".ps1",
    ".sh",
    ".php",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".zip",
    ".tar",
    ".gz",
    ".rar",
    ".7z",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".webp",
    ".svg",
    ".ico",
}

BLOCKED_MIME_PREFIXES = ("text/", "image/", "font/")
BLOCKED_EXACT_MIMES = {
    "application/x-msdownload",
    "application/x-dosexec",
    "application/pdf",
    "application/zip",
    "application/json",
    "application/javascript",
    "application/xml",
}

MIME_BY_EXTENSION = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/opus",
    ".flac": "audio/flac",
    ".wma": "audio/x-ms-wma",
    ".amr": "audio/amr",
    ".aiff": "audio/aiff",
    ".aif": "audio/aiff",
    ".mp4": "video/mp4",
    ".mpeg": "video/mpeg",
    ".mpg": "video/mpeg",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".webm": "video/webm",
    ".3gp": "video/3gpp",
}


@dataclass(frozen=True)
class ValidatedAudioMetadata:
    extension: str
    canonical_mime_type: str
    file_size_bytes: int
    duration_seconds: float
    sha256_checksum: str
    raw_bytes: bytes
    normalized_wav_bytes: bytes | None = None


def _resolve_binary(configured_name: str, exe_name: str, error_label: str) -> str:
    if shutil.which(configured_name):
        return configured_name
    local_ffmpeg_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ffmpeg"
    if local_ffmpeg_dir.exists():
        match = next(local_ffmpeg_dir.rglob(exe_name), None)
        if match:
            return str(match)
    raise ValidationError({"audio_file": f"Media inspection service ({error_label}) is unavailable."})


def _resolve_ffprobe() -> str:
    return _resolve_binary(getattr(settings, "FFPROBE_BIN", "ffprobe"), "ffprobe.exe", "ffprobe")


def _resolve_ffmpeg() -> str:
    return _resolve_binary(getattr(settings, "FFMPEG_BIN", "ffmpeg"), "ffmpeg.exe", "ffmpeg")


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not remove temporary media file %s: %s", path.name, exc)


def _reject_disguised_executable_or_empty(header: bytes) -> None:
    if len(header) < 12:
        raise ValidationError({"audio_file": "Uploaded media file is too small or corrupted."})
    if header.startswith(b"MZ") or header.startswith(b"\x7fELF") or header.startswith(b"#!"):
        raise ValidationError({"audio_file": "Executable or script files cannot be uploaded as voice references."})


def _canonical_mime_for_probe(
    *,
    ext: str,
    declared_mime: str,
    has_video_track: bool,
    format_names: set[str],
    codec_name: str,
) -> str:
    if ext == ".wav" and "wav" in format_names and codec_name.startswith("pcm_") and not has_video_track:
        return "audio/wav"
    if ext == ".mp3" and "mp3" in format_names and codec_name in {"mp3", "mp3float"} and not has_video_track:
        return "audio/mpeg"
    if ext == ".mp4" and not has_video_track:
        return "audio/mp4"
    if ext in {".mpeg", ".mpg"} and not has_video_track:
        return "audio/mpeg"
    if ext == ".webm" and not has_video_track:
        return "audio/webm"
    if ext in MIME_BY_EXTENSION:
        return MIME_BY_EXTENSION[ext]
    if declared_mime and (declared_mime.startswith("audio/") or declared_mime.startswith("video/")):
        return declared_mime
    guessed, _ = mimetypes.guess_type(f"sample{ext}")
    if guessed and (guessed.startswith("audio/") or guessed.startswith("video/")):
        return guessed
    return "video/mp4" if has_video_track else "audio/mpeg"


def validate_voice_upload(uploaded_file, *, user_id, project_id) -> ValidatedAudioMetadata:
    """Validate any audio/video voice input (.mp3, .mp4, .wav, .mpeg, etc.) via ffprobe and normalize non-WAV/MP3 tracks.

    Never runs ASR, speech recognition, or transcription.
    """
    if uploaded_file is None:
        raise ValidationError({"audio_file": "Please select an audio or video file containing your voice."})

    _, ext = os.path.splitext(uploaded_file.name or "")
    ext = ext.lower()
    if ext in BLOCKED_NON_MEDIA_EXTENSIONS:
        raise ValidationError(
            {"audio_file": f"Unsupported file type '{ext}'. Please upload an audio or video file such as MP3, WAV, MP4, or MPEG."}
        )

    max_bytes = settings.MAX_REFERENCE_AUDIO_MB * 1024 * 1024
    if uploaded_file.size <= 0:
        raise ValidationError({"audio_file": "Uploaded file is empty."})
    if uploaded_file.size > max_bytes:
        raise ValidationError(
            {"audio_file": f"Media file exceeds the maximum limit of {settings.MAX_REFERENCE_AUDIO_MB} MB."}
        )

    declared_mime = (getattr(uploaded_file, "content_type", "") or "").split(";")[0].strip().lower()
    if declared_mime and (
        declared_mime.startswith(BLOCKED_MIME_PREFIXES) or declared_mime in BLOCKED_EXACT_MIMES
    ):
        raise ValidationError(
            {"audio_file": f"Unsupported MIME type '{declared_mime}'. Please upload an audio or video file."}
        )

    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)
    raw_bytes = uploaded_file.read()
    if len(raw_bytes) != uploaded_file.size:
        raise ValidationError({"audio_file": "Incomplete file upload received."})
    if len(raw_bytes) > max_bytes:
        raise ValidationError(
            {"audio_file": f"Media file exceeds the maximum limit of {settings.MAX_REFERENCE_AUDIO_MB} MB."}
        )

    _reject_disguised_executable_or_empty(raw_bytes[:64])

    safe_ext = ext if ext and len(ext) <= 10 else ".bin"
    storage = get_storage_backend()
    temp_rel_path = f"temporary/{user_id}/{project_id}/probe_{uuid.uuid4().hex}{safe_ext}"
    try:
        temp_abs_path = storage.save_bytes(temp_rel_path, raw_bytes)
    except StorageError as exc:
        logger.error("Failed saving temp media file for inspection: %s", exc)
        raise ValidationError({"audio_file": "Unable to stage uploaded media file on server storage."}) from exc
    norm_abs_path = temp_abs_path.with_name(f"norm_{uuid.uuid4().hex}.wav")

    normalized_wav_bytes: bytes | None = None
    try:
        ffprobe_bin = _resolve_ffprobe()
        try:
            proc = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(temp_abs_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            logger.warning("ffprobe failed on %s: %s", safe_ext, type(exc).__name__)
            raise ValidationError(
                {"audio_file": "Timed out or failed while inspecting media file metadata."}
            ) from exc

        if proc.returncode != 0 or not (proc.stdout or "").strip():
            raise ValidationError({"audio_file": "Uploaded file could not be decoded as valid audio or video media."})

        try:
            probe = json.loads(proc.stdout)
        except ValueError as exc:
            raise ValidationError({"audio_file": "Could not parse media stream metadata from uploaded file."}) from exc
        streams = probe.get("streams") or []
        audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
        video_streams = [
            s
            for s in streams
            if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")
        ]
        if not audio_streams:
            raise ValidationError({"audio_file": "Uploaded file does not contain a valid audio track."})

        codec_name = (audio_streams[0].get("codec_name") or "").lower()
        format_names = set((probe.get("format", {}).get("format_name") or "").lower().split(","))
        has_video_track = bool(video_streams)

        canonical_mime = _canonical_mime_for_probe(
            ext=ext,
            declared_mime=declared_mime,
            has_video_track=has_video_track,
            format_names=format_names,
            codec_name=codec_name,
        )[:64]

        raw_duration = (probe.get("format") or {}).get("duration") or audio_streams[0].get("duration")
        try:
            duration = round(float(raw_duration), 2)
        except (TypeError, ValueError):
            raise ValidationError({"audio_file": "Unable to determine audio duration."})
        if not math.isfinite(duration):
            raise ValidationError({"audio_file": "Unable to determine valid finite audio duration."})

        if duration < MIN_DURATION_SECONDS:
            raise ValidationError(
                {"audio_file": f"Audio recording must be at least {int(MIN_DURATION_SECONDS)} second long."}
            )
        if duration > settings.MAX_REFERENCE_AUDIO_SECONDS:
            raise ValidationError(
                {
                    "audio_file": (
                        f"Audio duration ({duration:.1f}s) exceeds maximum allowed "
                        f"{settings.MAX_REFERENCE_AUDIO_SECONDS} seconds."
                    )
                }
            )

        # Extract normalized PCM WAV track for non-WAV/MP3 inputs (e.g. .mp4, .mpeg, .m4a, .ogg, etc.)
        # so browser <audio> preview and audio processing always receive a clean audio-only WAV stream.
        is_direct_browser_audio = canonical_mime in {"audio/wav", "audio/mpeg"} and not has_video_track
        if not is_direct_browser_audio:
            ffmpeg_bin = _resolve_ffmpeg()
            try:
                extract = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-v",
                        "error",
                        "-i",
                        str(temp_abs_path),
                        "-vn",
                        "-map",
                        "0:a:0",
                        "-map_metadata",
                        "-1",
                        "-ac",
                        "1",
                        "-ar",
                        "24000",
                        "-c:a",
                        "pcm_s16le",
                        str(norm_abs_path),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                    check=False,
                )
            except (subprocess.TimeoutExpired, OSError) as exc:
                logger.warning("ffmpeg audio extraction failed on %s: %s", safe_ext, type(exc).__name__)
                raise ValidationError(
                    {"audio_file": "Audio extraction from the uploaded media file timed out or failed."}
                ) from exc
            if extract.returncode != 0 or not norm_abs_path.exists():
                raise ValidationError(
                    {"audio_file": "Could not extract a valid voice audio track from the uploaded media file."}
                )
            normalized_wav_bytes = norm_abs_path.read_bytes()
    finally:
        _safe_unlink(temp_abs_path)
        _safe_unlink(norm_abs_path)

    checksum = hashlib.sha256(raw_bytes).hexdigest()
    return ValidatedAudioMetadata(
        extension=ext or ".bin",
        canonical_mime_type=canonical_mime,
        file_size_bytes=len(raw_bytes),
        duration_seconds=duration,
        sha256_checksum=checksum,
        raw_bytes=raw_bytes,
        normalized_wav_bytes=normalized_wav_bytes,
    )
