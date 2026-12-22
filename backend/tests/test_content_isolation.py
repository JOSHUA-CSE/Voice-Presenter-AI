from datetime import timedelta
import json
from pathlib import Path

import httpx
import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from consent.models import VoiceConsentRecord
from projects.models import Project
from uploads.models import VoiceProfile

User = get_user_model()


def test_content_app_never_imports_uploads_voice_or_tts():
    """Verify architectural air-gap: content/ has zero imports from uploads, consent, voice, or TTS modules."""
    content_dir = Path(settings.BASE_DIR) / "content"
    forbidden = ("uploads", "consent", "voice", "elevenlabs", "fish", "f5_tts")
    for py_file in content_dir.rglob("*.py"):
        if "migrations" in py_file.parts:
            continue
        source = py_file.read_text(encoding="utf-8")
        for mod in forbidden:
            assert f"import {mod}" not in source, f"Forbidden import '{mod}' found in {py_file}"
            assert f"from {mod}" not in source, f"Forbidden import '{mod}' found in {py_file}"


@pytest.mark.django_db
def test_voice_recordings_never_passed_to_tavily_or_groq(settings, monkeypatch):
    """Spy on outbound Tavily & Groq payloads when a VoiceProfile exists on the project."""
    settings.BACKGROUND_EXECUTION_MODE = "sync"
    settings.LLM_PROVIDER = "groq"
    settings.GROQ_API_KEY = "gsk_test"
    settings.GROQ_MODEL = "llama-3.3-70b-versatile"
    settings.GROQ_VERIFY_MODEL = True
    settings.TAVILY_API_KEY = "tvly-test"

    captured_tavily_queries = []
    captured_groq_payloads = []

    class SpyTavilyClient:
        def __init__(self, api_key):
            pass

        def search(self, **kwargs):
            captured_tavily_queries.append(kwargs.get("query", ""))
            return {
                "results": [
                    {
                        "title": "Trusted Hydroponics Guide",
                        "url": "https://extension.umn.edu/hydroponics",
                        "content": "Hydroponics grows plants in mineral nutrient solutions.",
                        "score": 0.9,
                    }
                ]
            }

    class SpyHttpxClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def request(self, method, path, headers=None, json=None):
            if method == "GET" and path == "/models":
                return httpx.Response(
                    status_code=200,
                    json={"data": [{"id": "llama-3.3-70b-versatile", "active": True}]},
                    request=httpx.Request("GET", "https://api.groq.com/openai/v1/models"),
                )
            captured_groq_payloads.append(str(json or {}))
            payload = {
                "title": "Urban Hydroponics Systems",
                "learning_objectives": ["Understand hydroponics basics"],
                "slides": [
                    {
                        "slide_order": 1,
                        "slide_id": "s01",
                        "layout": "title",
                        "title": "Urban Hydroponics",
                        "key_points": ["Soilless cultivation"],
                        "explanation": "Introduces urban hydroponics.",
                        "narration_text": "Welcome to urban hydroponics.",
                        "visual_brief": "Title slide",
                        "source_ids": [],
                        "estimated_duration_seconds": 15.0,
                    },
                    {
                        "slide_order": 2,
                        "slide_id": "s02",
                        "layout": "bullets",
                        "title": "Nutrient Solutions",
                        "key_points": ["Mineral balance"],
                        "explanation": "Explains mineral solutions.",
                        "narration_text": "Plants receive balanced minerals directly.",
                        "visual_brief": "Diagram",
                        "source_ids": ["src_01"],
                        "estimated_duration_seconds": 20.0,
                    },
                    {
                        "slide_order": 3,
                        "slide_id": "s03",
                        "layout": "summary",
                        "title": "Conclusion",
                        "key_points": ["Water efficiency"],
                        "explanation": "Summarizes benefits.",
                        "narration_text": "Thank you for watching.",
                        "visual_brief": "Summary",
                        "source_ids": ["src_01"],
                        "estimated_duration_seconds": 15.0,
                    },
                ],
            }
            return httpx.Response(
                status_code=200,
                json={"choices": [{"message": {"content": json_lib.dumps(payload)}}]},
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
            )

    json_lib = json
    monkeypatch.setattr("content.research_adapter.TavilyClient", SpyTavilyClient)
    monkeypatch.setattr("content.llm_adapter.httpx.Client", SpyHttpxClient)

    user = User.objects.create_user(email="iso@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Urban Hydroponics",
        topic="Urban Hydroponics Systems",
        output_format="PPT",
    )
    consent = VoiceConsentRecord.objects.create(user=user, project=project, consent_confirmed=True)
    secret_marker = "SECRET_VOICE_MARKER_DO_NOT_LEAK"
    VoiceProfile.objects.create(
        user=user,
        project=project,
        consent_record=consent,
        audio_file=f"voice_references/{user.id}/{project.id}/{secret_marker}.wav",
        mime_type="audio/wav",
        file_size_bytes=512000,
        duration_seconds="30.00",
        sha256_checksum="c" * 64,
        expires_at=timezone.now() + timedelta(hours=24),
    )

    client = APIClient()
    client.force_authenticate(user=user)
    res = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    assert res.status_code == 202

    assert len(captured_tavily_queries) == 1
    assert "Urban Hydroponics Systems" in captured_tavily_queries[0]
    assert secret_marker not in captured_tavily_queries[0]
    assert "voice_references" not in captured_tavily_queries[0]

    assert len(captured_groq_payloads) == 1
    assert "Urban Hydroponics Systems" in captured_groq_payloads[0]
    assert secret_marker not in captured_groq_payloads[0]
    assert "voice_references" not in captured_groq_payloads[0]
    assert "audio/wav" not in captured_groq_payloads[0]
