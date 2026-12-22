from array import array
import logging
import math
from pathlib import Path
import re
import subprocess
import tempfile
import wave

from uploads.validators import _resolve_ffmpeg

logger = logging.getLogger(__name__)

MIN_TEMPO = 0.72
MAX_TEMPO = 1.15
DEADBAND_LOW = 0.96
DEADBAND_HIGH = 1.06
FRAME_MS = 20
MAX_INTERNAL_PAUSE_FRAMES = 20  # 400ms


def _decode_to_mono_wav(src_path: Path, dest_wav: Path) -> bool:
    """Decode any supported audio format into 24 kHz mono 16-bit PCM WAV for speech-rate analysis."""
    try:
        ffmpeg_bin = _resolve_ffmpeg()
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(src_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "24000",
                "-c:a",
                "pcm_s16le",
                str(dest_wav),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        return proc.returncode == 0 and dest_wav.is_file() and dest_wav.stat().st_size > 44
    except Exception:
        return False


def _measure_pcm_wav_speech_seconds(wav_path: Path) -> float | None:
    """Measure active speech duration (in seconds) of a 16-bit PCM WAV, trimming dead silence."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sample_rate = wf.getframerate()
            num_frames = wf.getnframes()
            if sampwidth != 2 or sample_rate <= 0 or num_frames <= 0:
                return None
            raw = wf.readframes(num_frames)
    except (wave.Error, OSError):
        return None

    samples = array("h")
    samples.frombytes(raw)
    if channels > 1:
        samples = samples[::channels]

    step = max(1, (sample_rate * FRAME_MS) // 1000)
    frame_rms: list[float] = []
    for idx in range(0, len(samples), step):
        chunk = samples[idx : idx + step]
        if not chunk:
            continue
        mean_sq = sum(s * s for s in chunk) / len(chunk)
        frame_rms.append(math.sqrt(mean_sq))

    if not frame_rms:
        return None

    peak_rms = max(frame_rms)
    # Ignore pure digital silence / constant-DC test fixtures
    if peak_rms < 150.0:
        return None

    threshold = max(180.0, peak_rms * 0.08)
    active_indices = [i for i, val in enumerate(frame_rms) if val >= threshold]
    if not active_indices:
        return None

    first = active_indices[0]
    last = active_indices[-1]
    effective_frames = 0
    silent_run = 0
    for val in frame_rms[first : last + 1]:
        if val >= threshold:
            effective_frames += 1 + min(silent_run, MAX_INTERNAL_PAUSE_FRAMES)
            silent_run = 0
        else:
            silent_run += 1

    return round((effective_frames * FRAME_MS) / 1000.0, 3)


def measure_active_speech_seconds(audio_path: Path, *, work_dir: Path) -> float | None:
    """Return active articulation duration in seconds for WAV or non-WAV audio files."""
    if not audio_path.is_file():
        return None

    if audio_path.suffix.lower() == ".wav":
        direct = _measure_pcm_wav_speech_seconds(audio_path)
        if direct is not None:
            return direct

    decoded_wav = work_dir / f"analyze_{audio_path.stem}.wav"
    if _decode_to_mono_wav(audio_path, decoded_wav):
        return _measure_pcm_wav_speech_seconds(decoded_wav)
    return None


def _spoken_char_count(text: str) -> int:
    return len(re.sub(r"[^\w]", "", text or ""))


def match_output_speed_to_reference(
    *,
    reference_audio_path: Path,
    reference_text: str,
    generated_wav_bytes: bytes,
    target_text: str,
    request_id: str = "",
) -> bytes:
    """Match generated WAV speaking speed to the user's input voice speed using pitch-preserving atempo."""
    ref_chars = _spoken_char_count(reference_text)
    out_chars = _spoken_char_count(target_text)
    if ref_chars < 8 or out_chars < 8:
        return generated_wav_bytes

    with tempfile.TemporaryDirectory(prefix="vp_pace_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        out_wav = tmp_dir / "generated.wav"
        out_wav.write_bytes(generated_wav_bytes)

        ref_speech_sec = measure_active_speech_seconds(reference_audio_path, work_dir=tmp_dir)
        out_speech_sec = measure_active_speech_seconds(out_wav, work_dir=tmp_dir)

        if not ref_speech_sec or not out_speech_sec or ref_speech_sec < 0.8 or out_speech_sec < 0.5:
            return generated_wav_bytes

        ref_rate = ref_chars / ref_speech_sec
        out_rate = out_chars / out_speech_sec
        if out_rate <= 0:
            return generated_wav_bytes

        raw_tempo = ref_rate / out_rate
        if DEADBAND_LOW <= raw_tempo <= DEADBAND_HIGH:
            return generated_wav_bytes

        tempo = max(MIN_TEMPO, min(MAX_TEMPO, raw_tempo))
        paced_wav = tmp_dir / "paced.wav"
        try:
            ffmpeg_bin = _resolve_ffmpeg()
            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(out_wav),
                    "-filter:a",
                    f"atempo={tempo:.3f}",
                    "-c:a",
                    "pcm_s16le",
                    "-ar",
                    "24000",
                    "-ac",
                    "1",
                    str(paced_wav),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
            if proc.returncode != 0 or not paced_wav.is_file() or paced_wav.stat().st_size <= 44:
                logger.warning("Speed matching ffmpeg atempo failed request_id=%s", request_id)
                return generated_wav_bytes

            paced_bytes = paced_wav.read_bytes()
            with wave.open(str(paced_wav), "rb") as wf:
                if wf.getnframes() <= 0:
                    return generated_wav_bytes

            logger.info(
                "Matched output voice speed request_id=%s ref_rate=%.2f out_rate=%.2f tempo=%.3f",
                request_id,
                ref_rate,
                out_rate,
                tempo,
            )
            return paced_bytes
        except Exception:
            logger.warning("Speed matching skipped due to exception request_id=%s", request_id)
            return generated_wav_bytes
