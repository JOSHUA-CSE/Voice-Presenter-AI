from dataclasses import dataclass
import io
import logging
import mimetypes
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import uuid
import wave

from django.conf import settings
from gradio_client import Client, handle_file
from gradio_client.exceptions import AppError, AuthenticationError, ValidationError as GradioValidationError
import httpx

from .speed_matcher import match_output_speed_to_reference

logger = logging.getLogger(__name__)

_DISALLOWED_MIME_PREFIXES = ("text/", "image/", "font/")
_DISALLOWED_EXACT_MIMES = {
    "application/json",
    "application/javascript",
    "application/pdf",
    "application/xml",
    "application/zip",
    "application/x-msdownload",
    "application/x-dosexec",
}

_SEMAPHORE_LOCK = threading.Lock()
_SEMAPHORE_CAPACITY = 0
_INFERENCE_SEMAPHORE: threading.BoundedSemaphore | None = None


class TTSError(Exception):
    """User-safe error raised when Hugging Face F5-TTS communication or synthesis fails."""

    def __init__(self, code: str, message: str, *, status_code: int = 502):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


HuggingFaceF5Error = TTSError


@dataclass(frozen=True)
class SynthesizedAudioResult:
    audio_bytes: bytes
    mime_type: str
    extension: str


def _get_inference_semaphore(max_concurrency: int) -> threading.BoundedSemaphore:
    global _SEMAPHORE_CAPACITY, _INFERENCE_SEMAPHORE
    with _SEMAPHORE_LOCK:
        if _INFERENCE_SEMAPHORE is None or _SEMAPHORE_CAPACITY != max_concurrency:
            _INFERENCE_SEMAPHORE = threading.BoundedSemaphore(value=max_concurrency)
            _SEMAPHORE_CAPACITY = max_concurrency
        return _INFERENCE_SEMAPHORE


def read_hf_f5_config() -> dict:
    """Read Hugging Face ZeroGPU F5-TTS settings from Django configuration."""
    enabled = bool(getattr(settings, "HF_F5_ENABLED", True))
    synthesis_enabled = bool(getattr(settings, "ENABLE_VOICE_SYNTHESIS", True))
    space_id = (getattr(settings, "HF_F5_SPACE_ID", "JOSHUACSE/voice-cloner-f5-tts") or "").strip()
    api_name = (getattr(settings, "HF_F5_API_NAME", "/generate") or "/generate").strip()
    if api_name and not api_name.startswith("/"):
        api_name = f"/{api_name}"
    timeout_seconds = float(getattr(settings, "HF_F5_TIMEOUT_SECONDS", 180.0) or 180.0)
    max_concurrency = max(1, min(int(getattr(settings, "HF_F5_MAX_CONCURRENCY", 2) or 2), 10))
    hf_token = (getattr(settings, "HF_TOKEN", "") or "").strip()
    return {
        "enabled": enabled,
        "synthesis_enabled": synthesis_enabled,
        "space_id": space_id,
        "api_name": api_name,
        "timeout_seconds": max(10.0, timeout_seconds),
        "max_concurrency": max_concurrency,
        "hf_token": hf_token,
        "token_configured": bool(hf_token),
        "space_configured": bool(space_id) and "/" in space_id,
    }


def require_hf_f5_config() -> dict:
    """Validate that Hugging Face F5-TTS is enabled and required Space settings are configured."""
    cfg = read_hf_f5_config()
    if not cfg["synthesis_enabled"]:
        raise TTSError(
            "VOICE_SYNTHESIS_DISABLED",
            "Voice synthesis is disabled on the backend (ENABLE_VOICE_SYNTHESIS=false).",
            status_code=503,
        )
    if not cfg["enabled"]:
        raise TTSError(
            "HF_F5_DISABLED",
            "Hugging Face F5-TTS is disabled in backend settings (HF_F5_ENABLED=false).",
            status_code=503,
        )
    if not cfg["space_configured"]:
        raise TTSError(
            "TTS_NOT_CONFIGURED",
            "HF_F5_SPACE_ID is missing or invalid in backend environment configuration.",
            status_code=503,
        )
    return cfg


def _sanitize_error_text(raw: str, *, hf_token: str = "") -> str:
    cleaned = (raw or "").strip()
    if hf_token and hf_token in cleaned:
        cleaned = cleaned.replace(hf_token, "[REDACTED]")
    cleaned = re.sub(r"hf_[A-Za-z0-9]{10,}", "[REDACTED]", cleaned)
    cleaned = re.sub(r"[A-Za-z]:\\[^\s'\"]+", "[PATH]", cleaned)
    cleaned = re.sub(r"/(?:tmp|var|home|content|Users)/[^\s'\"]+", "[PATH]", cleaned)
    return cleaned[:300]


def _stage_reference_audio(
    reference_audio,
    *,
    staging_dir: Path,
    request_id: str,
    filename: str | None = None,
    content_type: str | None = None,
) -> Path:
    """Validate reference audio and stage it under an isolated per-request temporary file."""
    if reference_audio is None:
        raise TTSError(
            "MISSING_REFERENCE_AUDIO",
            "A reference audio recording is required for F5-TTS voice cloning.",
            status_code=400,
        )

    source = reference_audio
    resolved_name = filename
    resolved_mime = content_type

    if isinstance(source, tuple):
        if len(source) >= 2:
            resolved_name = resolved_name or source[0]
            source = source[1]
        if len(source) >= 3:
            resolved_mime = resolved_mime or source[2]

    if isinstance(source, (str, Path)):
        src_path = Path(source)
        if not src_path.is_file():
            raise TTSError(
                "MISSING_REFERENCE_AUDIO",
                "Reference audio file could not be found.",
                status_code=400,
            )
        resolved_name = resolved_name or src_path.name
        if not resolved_mime:
            guessed, _ = mimetypes.guess_type(resolved_name)
            resolved_mime = guessed or "audio/wav"
        resolved_mime = resolved_mime.split(";")[0].strip().lower()
        _validate_mime_and_header(
            mime_type=resolved_mime,
            header=src_path.read_bytes()[:32] if src_path.stat().st_size > 0 else b"",
        )
        ext = Path(resolved_name).suffix.lower()[:10] or ".wav"
        dest_path = staging_dir / f"ref_{request_id}_{uuid.uuid4().hex[:8]}{ext}"
        shutil.copyfile(src_path, dest_path)
        return dest_path

    if isinstance(source, (bytes, bytearray)):
        raw_bytes = bytes(source)
        resolved_name = resolved_name or "reference.wav"
        if not resolved_mime:
            guessed, _ = mimetypes.guess_type(resolved_name)
            resolved_mime = guessed or "audio/wav"
        resolved_mime = resolved_mime.split(";")[0].strip().lower()
        _validate_mime_and_header(mime_type=resolved_mime, header=raw_bytes[:32])
        ext = Path(resolved_name).suffix.lower()[:10] or ".wav"
        dest_path = staging_dir / f"ref_{request_id}_{uuid.uuid4().hex[:8]}{ext}"
        dest_path.write_bytes(raw_bytes)
        return dest_path

    if not hasattr(source, "read"):
        raise TTSError(
            "INVALID_REFERENCE_AUDIO",
            "Reference audio must be provided as an audio file object or path.",
            status_code=400,
        )

    resolved_name = os.path.basename(resolved_name or getattr(source, "name", "") or "reference.wav")
    if not resolved_mime:
        resolved_mime = getattr(source, "content_type", None)
    if not resolved_mime:
        guessed, _ = mimetypes.guess_type(resolved_name)
        resolved_mime = guessed or "audio/wav"
    resolved_mime = resolved_mime.split(";")[0].strip().lower()

    if hasattr(source, "seek"):
        source.seek(0)
    header = source.read(32)
    if hasattr(source, "seek"):
        source.seek(0)

    _validate_mime_and_header(mime_type=resolved_mime, header=header)

    ext = Path(resolved_name).suffix.lower()[:10] or ".wav"
    dest_path = staging_dir / f"ref_{request_id}_{uuid.uuid4().hex[:8]}{ext}"
    with open(dest_path, "wb") as out_f:
        if hasattr(source, "seek"):
            shutil.copyfileobj(source, out_f)
            source.seek(0)
        else:
            out_f.write(header)
            shutil.copyfileobj(source, out_f)

    if dest_path.stat().st_size <= 0:
        raise TTSError(
            "MISSING_REFERENCE_AUDIO",
            "Reference audio file is empty.",
            status_code=400,
        )
    return dest_path


def _validate_mime_and_header(*, mime_type: str, header: bytes) -> None:
    if mime_type.startswith(_DISALLOWED_MIME_PREFIXES) or mime_type in _DISALLOWED_EXACT_MIMES:
        raise TTSError(
            "INVALID_REFERENCE_AUDIO",
            f"Unsupported reference audio format '{mime_type}'.",
            status_code=400,
        )
    if not header:
        raise TTSError(
            "MISSING_REFERENCE_AUDIO",
            "Reference audio file is empty.",
            status_code=400,
        )
    lowered = header.lstrip().lower()
    if (
        header.startswith((b"MZ", b"\x7fELF", b"#!"))
        or lowered.startswith((b"<html", b"<!doctype", b"{"))
    ):
        raise TTSError(
            "INVALID_REFERENCE_AUDIO",
            "Reference audio file is not valid audio media.",
            status_code=400,
        )


def _validate_wav_bytes(audio_bytes: bytes) -> None:
    if not audio_bytes or len(audio_bytes) <= 44:
        raise TTSError(
            "TTS_INVALID_AUDIO",
            "Hugging Face F5-TTS returned an empty or truncated audio file.",
            status_code=502,
        )
    if audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
        raise TTSError(
            "TTS_INVALID_AUDIO",
            "Hugging Face F5-TTS response is missing a valid RIFF/WAVE header.",
            status_code=502,
        )
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            if wf.getnframes() <= 0 or wf.getframerate() <= 0:
                raise TTSError(
                    "TTS_INVALID_AUDIO",
                    "Hugging Face F5-TTS returned an empty WAV audio stream.",
                    status_code=502,
                )
    except wave.Error as exc:
        raise TTSError(
            "TTS_INVALID_AUDIO",
            "Hugging Face F5-TTS returned a corrupted WAV file.",
            status_code=502,
        ) from exc


def _extract_result_filepath(result) -> Path:
    candidate = result
    if isinstance(candidate, (list, tuple)) and candidate:
        candidate = candidate[0]
    if isinstance(candidate, dict):
        candidate = candidate.get("path") or candidate.get("url")
    if not isinstance(candidate, (str, Path)) or not str(candidate).strip():
        raise TTSError(
            "TTS_INVALID_AUDIO",
            "Hugging Face F5-TTS did not return a valid generated WAV file path.",
            status_code=502,
        )
    path = Path(str(candidate))
    if not path.is_file():
        raise TTSError(
            "TTS_INVALID_AUDIO",
            "Generated WAV file from Hugging Face F5-TTS is missing or unreadable.",
            status_code=502,
        )
    return path


def _map_gradio_exception(exc: Exception, *, hf_token: str = "") -> TTSError:
    if isinstance(exc, TTSError):
        return exc
    if isinstance(exc, AuthenticationError):
        return TTSError(
            "TTS_AUTH_ERROR",
            "Hugging Face Space authentication failed. Verify HF_TOKEN on the backend.",
            status_code=502,
        )
    if isinstance(exc, GradioValidationError):
        detail = _sanitize_error_text(str(exc), hf_token=hf_token)
        return TTSError(
            "TTS_VALIDATION_ERROR",
            detail or "Hugging Face Space rejected the voice generation parameters.",
            status_code=400,
        )
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return TTSError(
            "TTS_TIMEOUT",
            "Timed out waiting for Hugging Face ZeroGPU voice generation. Please retry.",
            status_code=504,
        )
    if isinstance(exc, AppError):
        raw = _sanitize_error_text(str(exc), hf_token=hf_token)
        lowered = raw.lower()
        if any(tok in lowered for tok in ("quota", "exceeded", "rate limit", "credit", "gpu duration")):
            return TTSError(
                "TTS_QUOTA_EXCEEDED",
                "Hugging Face ZeroGPU quota was exceeded. Please wait and try again later.",
                status_code=429,
            )
        if any(tok in lowered for tok in ("queue", "gpu", "allocation", "capacity", "busy", "no gpu")):
            return TTSError(
                "TTS_GPU_UNAVAILABLE",
                "Hugging Face ZeroGPU queue or GPU allocation failed. Please retry shortly.",
                status_code=503,
            )
        return TTSError(
            "TTS_GENERATION_FAILED",
            raw or "Hugging Face F5-TTS generation failed.",
            status_code=502,
        )
    if isinstance(exc, (httpx.HTTPError, ConnectionError, OSError)):
        return TTSError(
            "TTS_SPACE_UNAVAILABLE",
            "Hugging Face F5-TTS Space is currently unavailable or unreachable.",
            status_code=503,
        )
    raw = _sanitize_error_text(str(exc), hf_token=hf_token)
    lowered = raw.lower()
    if "401" in lowered or "403" in lowered or "unauthorized" in lowered or "token" in lowered:
        return TTSError(
            "TTS_AUTH_ERROR",
            "Hugging Face Space authentication failed. Verify HF_TOKEN on the backend.",
            status_code=502,
        )
    if any(tok in lowered for tok in ("space", "paused", "sleeping", "not found", "fetch config", "502", "503")):
        return TTSError(
            "TTS_SPACE_UNAVAILABLE",
            "Hugging Face F5-TTS Space is currently unavailable.",
            status_code=503,
        )
    return TTSError(
        "TTS_GENERATION_FAILED",
        raw or "Unexpected error during Hugging Face F5-TTS speech generation.",
        status_code=502,
    )


def check_connection(*, request_id: str | None = None) -> dict:
    """Verify configuration and probe the Hugging Face Gradio Space API contract."""
    req_id = request_id or uuid.uuid4().hex[:12]
    cfg = require_hf_f5_config()
    logger.info("Hugging Face F5-TTS probe started request_id=%s space=%s", req_id, cfg["space_id"])

    try:
        client = Client(
            cfg["space_id"],
            hf_token=cfg["hf_token"] or None,
            httpx_kwargs={"timeout": min(cfg["timeout_seconds"], 25.0)},
            download_files=False,
            verbose=False,
        )
        api_info = client.view_api(return_format="dict") or {}
    except Exception as exc:
        mapped = _map_gradio_exception(exc, hf_token=cfg["hf_token"])
        logger.warning(
            "Hugging Face F5-TTS probe failed request_id=%s code=%s",
            req_id,
            mapped.code,
        )
        raise mapped from exc

    named_endpoints = api_info.get("named_endpoints") or {}
    endpoint_meta = named_endpoints.get(cfg["api_name"])
    if not isinstance(endpoint_meta, dict):
        raise TTSError(
            "TTS_CONTRACT_MISMATCH",
            f"Hugging Face Space does not expose expected endpoint '{cfg['api_name']}'.",
            status_code=502,
        )

    params = endpoint_meta.get("parameters") or []
    request_fields = [
        p.get("parameter_name") or p.get("label") or ""
        for p in params
        if isinstance(p, dict)
    ] or ["reference_audio", "reference_text", "target_text"]

    logger.info(
        "Hugging Face F5-TTS probe succeeded request_id=%s space=%s endpoint=%s",
        req_id,
        cfg["space_id"],
        cfg["api_name"],
    )
    return {
        "provider": "f5_tts",
        "backend": "huggingface_zerogpu",
        "space_id": cfg["space_id"],
        "is_public_space": not cfg["token_configured"],
        "enabled": cfg["enabled"],
        "synthesis_enabled": cfg["synthesis_enabled"],
        "configured": True,
        "token_configured": cfg["token_configured"],
        "connected": True,
        "status": "CONNECTED",
        "message": f"Connected to Hugging Face ZeroGPU F5-TTS ({cfg['space_id']} {cfg['api_name']}).",
        "error_code": None,
        "timeout_seconds": cfg["timeout_seconds"],
        "max_concurrency": cfg["max_concurrency"],
        "contract": {
            "endpoint": cfg["api_name"],
            "method": "GRADIO_PREDICT",
            "content_type": "multipart/gradio",
            "request_fields": request_fields,
            "required_fields": ["reference_audio", "reference_text", "target_text"],
            "requires_reference_audio": True,
            "requires_reference_transcript": True,
            "response_mime_type": "audio/wav",
        },
    }


def generate_audio(
    reference_audio,
    reference_text: str,
    target_text: str,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    request_id: str | None = None,
) -> bytes:
    """Synthesize WAV speech via Hugging Face ZeroGPU Space using the user's reference audio and transcript."""
    req_id = request_id or uuid.uuid4().hex[:12]
    cfg = require_hf_f5_config()

    cleaned_ref_text = " ".join((reference_text or "").split()).strip()
    if not cleaned_ref_text:
        raise TTSError(
            "MISSING_REFERENCE_TEXT",
            "Reference transcript matching the uploaded voice recording is required.",
            status_code=400,
        )

    cleaned_target_text = " ".join((target_text or "").split()).strip()
    if not cleaned_target_text or len(cleaned_target_text) > 5000:
        raise TTSError(
            "INVALID_TARGET_TEXT",
            "Target text must be between 1 and 5000 characters.",
            status_code=400,
        )

    semaphore = _get_inference_semaphore(cfg["max_concurrency"])
    acquire_timeout = min(30.0, cfg["timeout_seconds"] / 2.0)

    with tempfile.TemporaryDirectory(prefix=f"hf_f5_{req_id}_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        staged_ref_path = _stage_reference_audio(
            reference_audio,
            staging_dir=tmp_dir,
            request_id=req_id,
            filename=filename,
            content_type=content_type,
        )

        logger.info(
            "Hugging Face F5-TTS synthesis started request_id=%s space=%s ref_ext=%s target_chars=%d",
            req_id,
            cfg["space_id"],
            staged_ref_path.suffix,
            len(cleaned_target_text),
        )

        acquired = semaphore.acquire(timeout=acquire_timeout)
        if not acquired:
            logger.warning("Hugging Face F5-TTS concurrency limit reached request_id=%s", req_id)
            raise TTSError(
                "TTS_CONCURRENCY_LIMIT",
                "Voice generation server is busy with other requests. Please retry in a moment.",
                status_code=429,
            )

        try:
            client = Client(
                cfg["space_id"],
                hf_token=cfg["hf_token"] or None,
                httpx_kwargs={"timeout": cfg["timeout_seconds"]},
                download_files=str(tmp_dir),
                verbose=False,
            )
            file_arg = handle_file(str(staged_ref_path))
            if hasattr(client, "submit"):
                job = client.submit(
                    reference_audio=file_arg,
                    reference_text=cleaned_ref_text,
                    target_text=cleaned_target_text,
                    api_name=cfg["api_name"],
                )
                try:
                    result = job.result(timeout=cfg["timeout_seconds"])
                except TimeoutError as exc:
                    try:
                        job.cancel()
                    except Exception:
                        pass
                    raise TTSError(
                        "TTS_TIMEOUT",
                        "Timed out waiting for Hugging Face ZeroGPU voice generation. Please retry.",
                        status_code=504,
                    ) from exc
            else:
                result = client.predict(
                    reference_audio=file_arg,
                    reference_text=cleaned_ref_text,
                    target_text=cleaned_target_text,
                    api_name=cfg["api_name"],
                )
        except Exception as exc:
            mapped = _map_gradio_exception(exc, hf_token=cfg["hf_token"])
            logger.warning(
                "Hugging Face F5-TTS synthesis failed request_id=%s code=%s",
                req_id,
                mapped.code,
            )
            raise mapped from exc
        finally:
            semaphore.release()

        out_path = _extract_result_filepath(result)
        audio_bytes = out_path.read_bytes()
        _validate_wav_bytes(audio_bytes)

        if getattr(settings, "HF_F5_MATCH_INPUT_SPEED", True):
            audio_bytes = match_output_speed_to_reference(
                reference_audio_path=staged_ref_path,
                reference_text=cleaned_ref_text,
                generated_wav_bytes=audio_bytes,
                target_text=cleaned_target_text,
                request_id=req_id,
            )

        # Explicitly unlink downloaded output if Gradio saved outside tmp_dir
        try:
            if out_path.exists() and not out_path.resolve().is_relative_to(tmp_dir.resolve()):
                out_path.unlink(missing_ok=True)
        except OSError:
            pass

        logger.info(
            "Hugging Face F5-TTS synthesis succeeded request_id=%s audio_bytes=%d",
            req_id,
            len(audio_bytes),
        )
        return audio_bytes
