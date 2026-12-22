from datetime import timedelta
import io
import math
from pathlib import Path
import struct
import wave

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.test import APIClient

from consent.models import VoiceConsentRecord
from content.models import Narration, Slide
from projects.models import Project
from rendering.video.renderer import probe_media_info
from storage.backends import get_storage_backend
from storage.models import RenderedFile
from uploads.models import VoiceProfile

User = get_user_model()


def _make_tone_wav(*, freq_hz: float = 220.0, duration_seconds: float = 1.0, sample_rate: int = 24000) -> bytes:
    num_frames = int(sample_rate * duration_seconds)
    pcm = b"".join(
        struct.pack("<h", int(10000 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)))
        for i in range(num_frames)
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def isolated_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    return settings.MEDIA_ROOT


def _seed_project_for_render(
    user,
    *,
    output_format: str = "PPT",
    theme: str = "executive_slate",
    with_ready_audio: bool = True,
):
    project = Project.objects.create(
        user=user,
        title=f"Unified Video ({output_format})",
        topic="Solar Microgrids and Energy Storage",
        output_format=output_format,
        theme=theme,
        approval_status=Project.ApprovalStatus.APPROVED,
        approved_version=1,
        draft_approved_at=timezone.now(),
        status=Project.Status.AWAITING_USER_REVIEW,
        active_draft_version=1,
    )
    consent = VoiceConsentRecord.objects.create(
        user=user,
        project=project,
        consent_confirmed=True,
        authorization_type=VoiceConsentRecord.AuthorizationType.SELF_OWNED,
    )
    ref_wav = _make_tone_wav(freq_hz=220.0, duration_seconds=1.2)
    profile = VoiceProfile(
        user=user,
        project=project,
        consent_record=consent,
        reference_text="This is my authorized speaker reference.",
        mime_type="audio/wav",
        file_size_bytes=len(ref_wav),
        duration_seconds="1.20",
        sha256_checksum="a" * 64,
        expires_at=timezone.now() + timedelta(hours=24),
    )
    profile.audio_file.save("ref.wav", ContentFile(ref_wav), save=True)

    slides_data = [
        (1, "s01", "title", "Solar Microgrids", ["Resilient local power", "Clean energy"]),
        (2, "s02", "bullets", "Battery Storage", ["Midday solar capture", "Evening discharge"]),
    ]
    storage = get_storage_backend()
    for order, key, layout, title, pts in slides_data:
        slide = Slide.objects.create(
            project=project,
            draft_version=1,
            slide_order=order,
            slide_key=key,
            layout=layout,
            title=title,
            key_points_json=pts,
            explanation=f"Detailed explanation for {title}.",
        )
        rel_audio = None
        audio_status = Narration.AudioStatus.PENDING
        audio_bytes = b""
        if with_ready_audio:
            audio_bytes = _make_tone_wav(freq_hz=200.0 + order * 80.0, duration_seconds=0.8)
            rel_audio = f"generated_audio/{user.id}/{project.id}/v1/{key}.wav"
            storage.save_bytes(rel_audio, audio_bytes)
            audio_status = Narration.AudioStatus.READY

        Narration.objects.create(
            project=project,
            slide=slide,
            voice_profile=profile if with_ready_audio else None,
            narration_text=f"Narration script for {title}.",
            estimated_duration_seconds="2.00",
            actual_audio_duration_seconds="0.80" if with_ready_audio else None,
            audio_relative_path=rel_audio,
            audio_mime_type="audio/wav" if with_ready_audio else None,
            audio_file_size_bytes=len(audio_bytes) if with_ready_audio else None,
            audio_status=audio_status,
            is_approved=True,
        )
    return project


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("output_format,theme", [("PPT", "executive_slate"), ("VIDEO", "academic_light")])
def test_both_ppt_and_video_render_unified_mp4_with_synced_voice(
    isolated_media, settings, output_format, theme
):
    """Both PPT and VIDEO project modes render a single synchronized MP4 video using existing READY WAVs."""
    settings.BACKGROUND_EXECUTION_MODE = "sync"

    user = User.objects.create_user(email=f"vid_{output_format.lower()}@example.com", password="StrongPassword!2026")
    other = User.objects.create_user(email=f"other_{output_format.lower()}@example.com", password="StrongPassword!2026")
    project = _seed_project_for_render(
        user,
        output_format=output_format,
        theme=theme,
        with_ready_audio=True,
    )

    client = APIClient()
    client.force_authenticate(user=user)

    res = client.post(f"/api/projects/{project.id}/generate-output", {}, format="json")
    assert res.status_code == 202
    assert res.data["state"] == "COMPLETED"
    assert res.data["task_type"] == "FINAL_OUTPUT"

    latest_res = client.get(f"/api/projects/{project.id}/output/latest")
    assert latest_res.status_code == 200
    assert latest_res.data["job"]["state"] == "COMPLETED"

    dl_res = client.get(f"/api/projects/{project.id}/download")
    assert dl_res.status_code == 200
    assert dl_res.data["delivered_format"] == "VIDEO"
    assert dl_res.data["is_mock"] is False
    assert dl_res.data["companion_assets"] == []
    primary = dl_res.data["primary_asset"]
    assert primary["type"] == "MP4"
    assert primary["filename"].endswith(".mp4")
    assert primary["mime_type"] == "video/mp4"
    assert primary["duration_seconds"] >= 2.0  # 2 x (0.8s audio + 0.35s tail pause)

    rf = RenderedFile.objects.get(id=primary["id"])
    abs_mp4 = isolated_media / rf.file.name
    assert abs_mp4.is_file()

    # Probe rendered MP4 with ffprobe to verify H.264 video + AAC audio sync
    probe = probe_media_info(abs_mp4)
    video_streams = [s for s in probe["streams"] if s.get("codec_type") == "video"]
    audio_streams = [s for s in probe["streams"] if s.get("codec_type") == "audio"]
    assert len(video_streams) == 1
    assert len(audio_streams) == 1
    assert video_streams[0]["width"] == 1280
    assert video_streams[0]["height"] == 720

    # Authenticated stream & attachment download
    stream_res = client.get(primary["url"])
    assert stream_res.status_code == 200
    assert stream_res["Content-Type"] == "video/mp4"
    assert stream_res["Cache-Control"] == "private, no-store"
    stream_bytes = b"".join(stream_res.streaming_content)
    stream_res.close()
    assert stream_bytes == abs_mp4.read_bytes()

    att_res = client.get(primary["download_url"])
    assert att_res.status_code == 200
    assert ".mp4" in att_res["Content-Disposition"]
    att_res.close()

    # Cross-user isolation
    other_client = APIClient()
    other_client.force_authenticate(user=other)
    assert other_client.post(f"/api/projects/{project.id}/generate-output", {}, format="json").status_code == 404
    assert other_client.get(f"/api/projects/{project.id}/download").status_code == 404
    assert other_client.get(primary["url"]).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_generate_output_synthesizes_missing_slide_audio_before_rendering_mp4(
    isolated_media, settings, monkeypatch
):
    """If slides lack READY audio, generate-output synthesizes missing WAVs via F5-TTS then renders MP4."""
    settings.BACKGROUND_EXECUTION_MODE = "sync"
    settings.ENABLE_VOICE_SYNTHESIS = True
    settings.HF_F5_ENABLED = True
    settings.HF_F5_SPACE_ID = "JOSHUACSE/voice-cloner-f5-tts"

    user = User.objects.create_user(email="autosynth@example.com", password="StrongPassword!2026")
    project = _seed_project_for_render(user, output_format="PPT", with_ready_audio=False)

    synth_wav = _make_tone_wav(freq_hz=330.0, duration_seconds=0.7)

    class FakeJob:
        def __init__(self, download_dir):
            self.download_dir = Path(download_dir)

        def result(self, timeout=None):
            out = self.download_dir / "synth.wav"
            out.write_bytes(synth_wav)
            return str(out)

    class FakeClient:
        def __init__(self, *_a, download_files=None, **_kw):
            self.download_dir = download_files

        def submit(self, **_kw):
            return FakeJob(self.download_dir)

    monkeypatch.setattr("voice.huggingface_f5_service.Client", FakeClient)
    monkeypatch.setattr("voice.huggingface_f5_service.handle_file", lambda p: {"path": p})

    client = APIClient()
    client.force_authenticate(user=user)
    res = client.post(f"/api/projects/{project.id}/generate-output", {}, format="json")
    assert res.status_code == 202
    assert res.data["state"] == "COMPLETED"

    dl_res = client.get(f"/api/projects/{project.id}/download")
    assert dl_res.status_code == 200
    assert dl_res.data["primary_asset"]["type"] == "MP4"
    assert Narration.objects.filter(project=project, audio_status=Narration.AudioStatus.READY).count() == 2
