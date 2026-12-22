from pathlib import Path

from django.conf import settings
from django.urls import get_resolver

FORBIDDEN_ASR_MODULES = {
    "whisper",
    "faster_whisper",
    "speech_recognition",
    "vosk",
    "deepspeech",
    "google.cloud.speech",
    "assemblyai",
    "transcribe",
}


def test_no_asr_or_transcription_imports_in_backend():
    """Verify the non-negotiable voice privacy rule: zero ASR/STT code paths exist."""
    backend_dir = Path(settings.BASE_DIR)
    for py_file in backend_dir.rglob("*.py"):
        if "tests" in py_file.parts or "migrations" in py_file.parts:
            continue
        source = py_file.read_text(encoding="utf-8")
        for forbidden in FORBIDDEN_ASR_MODULES:
            assert f"import {forbidden}" not in source, f"Forbidden ASR import '{forbidden}' in {py_file}"
            assert f"from {forbidden}" not in source, f"Forbidden ASR import '{forbidden}' in {py_file}"


def test_media_directory_not_exposed_via_public_urls():
    """Verify private media/ files are never exposed via Django static URL patterns."""
    resolver = get_resolver()
    patterns = [str(p.pattern) for p in resolver.url_patterns]
    assert not any(pat.startswith("media/") or pat == "^media/" for pat in patterns)

