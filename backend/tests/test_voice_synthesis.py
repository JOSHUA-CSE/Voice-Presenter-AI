from datetime import timedelta
import io
import json
import math
import os
from pathlib import Path
import struct
import wave

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from gradio_client.exceptions import AppError, AuthenticationError
import httpx
from rest_framework.test import APIClient

from audit.models import AuditEvent
from consent.models import VoiceConsentRecord
from content.models import Narration, ResearchSource, Slide
from jobs.models import GenerationJob
from projects.models import Project
from storage.backends import StorageDeleteError, StorageError, get_storage_backend
from uploads.models import VoiceProfile
from voice.huggingface_f5_service import check_connection, generate_audio
from voice.speed_matcher import match_output_speed_to_reference
from voice.tts_adapter import F5TTSAdapter, TTSError, get_tts_adapter

User = get_user_model()


def _make_sample_wav_bytes(
    duration_frames: int = 2400,
    sample_rate: int = 24000,
    sample_pattern: bytes = b"\x01\x00",
) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(sample_pattern * duration_frames)
    return buf.getvalue()


def _make_tone_wav_bytes(*, freq_hz: float = 220.0, duration_seconds: float = 2.5, sample_rate: int = 24000) -> bytes:
    num_frames = int(sample_rate * duration_seconds)
    pcm = b"".join(
        struct.pack("<h", int(12000 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)))
        for i in range(num_frames)
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


GRADIO_VIEW_API = {
    "named_endpoints": {
        "/generate": {
            "parameters": [
                {"parameter_name": "reference_audio", "label": "Reference Audio"},
                {"parameter_name": "reference_text", "label": "Reference Transcript"},
                {"parameter_name": "target_text", "label": "Target Text"},
            ],
            "returns": [{"label": "Generated Speech"}],
        }
    }
}


@pytest.fixture(autouse=True)
def isolated_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    return settings.MEDIA_ROOT


def _configure_hf_settings(settings):
    settings.BACKGROUND_EXECUTION_MODE = "sync"
    settings.ENABLE_VOICE_SYNTHESIS = True
    settings.HF_F5_ENABLED = True
    settings.HF_F5_SPACE_ID = "JOSHUACSE/voice-cloner-f5-tts"
    settings.HF_F5_API_NAME = "/generate"
    settings.HF_F5_TIMEOUT_SECONDS = 180.0
    settings.HF_F5_MAX_CONCURRENCY = 2
    settings.HF_TOKEN = "hf_super_secret_token_value_12345"


def _seed_ready_project(
    user,
    *,
    with_voice: bool = True,
    consent_confirmed: bool = True,
    approved: bool = True,
    reference_text: str = "Sample reference transcript.",
    wav_pattern: bytes = b"\x01\x00",
    single_slide: bool = False,
):
    project = Project.objects.create(
        user=user,
        title="Renewable Microgrids",
        topic="Solar Battery Microgrids for Resilient Communities",
        approval_status=Project.ApprovalStatus.APPROVED if approved else Project.ApprovalStatus.DRAFT,
        approved_version=1 if approved else None,
        draft_approved_at=timezone.now() if approved else None,
        status=Project.Status.AWAITING_USER_REVIEW,
        active_draft_version=1,
    )
    ResearchSource.objects.create(
        project=project,
        draft_version=1,
        source_key="src_01",
        title="Microgrid Overview",
        url="https://example.org/microgrids",
        publisher="example.org",
        snippet="Solar battery microgrids improve reliability.",
        accessed_at=timezone.now(),
    )
    s1 = Slide.objects.create(
        project=project,
        draft_version=1,
        slide_order=1,
        slide_key="s01",
        layout="title",
        title="Microgrid Foundations",
        key_points_json=["Local resilience"],
        explanation="Explains solar microgrid basics.",
        visual_brief="Title visual of community solar microgrid",
    )
    Narration.objects.create(
        project=project,
        slide=s1,
        narration_text="Welcome to this overview of solar microgrid foundations.",
        estimated_duration_seconds="8.00",
        is_approved=approved,
    )
    if not single_slide:
        s2 = Slide.objects.create(
            project=project,
            draft_version=1,
            slide_order=2,
            slide_key="s02",
            layout="bullets",
            title="Battery Storage Role",
            key_points_json=["Load balancing"],
            explanation="Battery banks balance solar intermittency.",
            visual_brief="Battery storage flow diagram",
        )
        Narration.objects.create(
            project=project,
            slide=s2,
            narration_text="Lithium iron phosphate batteries store midday solar surplus.",
            estimated_duration_seconds="9.00",
            is_approved=approved,
        )

    profile = None
    if with_voice:
        consent = VoiceConsentRecord.objects.create(
            user=user,
            project=project,
            consent_confirmed=consent_confirmed,
            authorization_type=VoiceConsentRecord.AuthorizationType.SELF_OWNED,
        )
        wav_bytes = _make_sample_wav_bytes(sample_pattern=wav_pattern)
        profile = VoiceProfile(
            user=user,
            project=project,
            consent_record=consent,
            reference_text=reference_text,
            mime_type="audio/wav",
            file_size_bytes=len(wav_bytes),
            duration_seconds="15.00",
            sha256_checksum="a" * 64,
            expires_at=timezone.now() + timedelta(hours=24),
        )
        profile.audio_file.save("sample_ref.wav", ContentFile(wav_bytes), save=True)
    return project, profile


def test_only_f5_tts_supported_and_legacy_engines_removed():
    assert isinstance(get_tts_adapter(), F5TTSAdapter)
    assert isinstance(get_tts_adapter("f5_tts"), F5TTSAdapter)
    assert isinstance(get_tts_adapter("huggingface_f5"), F5TTSAdapter)
    for removed in ("elevenlabs", "fish_audio", "groq"):
        with pytest.raises(TTSError) as exc:
            get_tts_adapter(removed)
        assert exc.value.code == "TTS_PROVIDER_UNSUPPORTED"


@pytest.mark.django_db
def test_hf_f5_config_and_connection_check(settings, monkeypatch):
    user = User.objects.create_user(email="hfstatus@example.com", password="StrongPassword!2026")
    project, _ = _seed_ready_project(user, with_voice=False, approved=False)
    client = APIClient()
    client.force_authenticate(user=user)

    # Missing Space ID -> UNCONFIGURED
    settings.ENABLE_VOICE_SYNTHESIS = True
    settings.HF_F5_ENABLED = True
    settings.HF_F5_SPACE_ID = ""
    res_uncfg = client.get(f"/api/projects/{project.id}/f5-tts/status")
    assert res_uncfg.status_code == 200
    assert res_uncfg.data["connected"] is False
    assert res_uncfg.data["status"] == "UNCONFIGURED"
    assert res_uncfg.data["error_code"] == "TTS_NOT_CONFIGURED"

    # Valid Space connection check via Gradio Client
    _configure_hf_settings(settings)

    class OkGradioClient:
        def __init__(self, src, hf_token=None, **_kwargs):
            assert src == "JOSHUACSE/voice-cloner-f5-tts"
            assert hf_token == "hf_super_secret_token_value_12345"

        def view_api(self, return_format="dict"):
            assert return_format == "dict"
            return GRADIO_VIEW_API

    monkeypatch.setattr("voice.huggingface_f5_service.Client", OkGradioClient)
    res_ok = client.get(f"/api/projects/{project.id}/f5-tts/status")
    assert res_ok.status_code == 200
    assert res_ok.data["connected"] is True
    assert res_ok.data["status"] == "CONNECTED"
    assert res_ok.data["backend"] == "huggingface_zerogpu"
    assert res_ok.data["contract"]["endpoint"] == "/generate"
    assert res_ok.data["contract"]["request_fields"] == ["reference_audio", "reference_text", "target_text"]
    assert "hf_super_secret_token_value_12345" not in json.dumps(res_ok.data)

    # Space unavailable -> TTS_SPACE_UNAVAILABLE
    class OfflineGradioClient:
        def __init__(self, *_args, **_kwargs):
            raise httpx.ConnectError("Space sleeping or unreachable")

    monkeypatch.setattr("voice.huggingface_f5_service.Client", OfflineGradioClient)
    res_off = client.get(f"/api/projects/{project.id}/f5-tts/status")
    assert res_off.status_code == 200
    assert res_off.data["connected"] is False
    assert res_off.data["error_code"] == "TTS_SPACE_UNAVAILABLE"

    with pytest.raises(TTSError) as exc_off:
        check_connection()
    assert exc_off.value.code == "TTS_SPACE_UNAVAILABLE"


def test_hf_f5_error_handling_and_temp_cleanup(settings, monkeypatch, caplog):
    _configure_hf_settings(settings)
    caplog.set_level("INFO")

    ref_wav = _make_sample_wav_bytes()

    # 1. Input validation errors
    with pytest.raises(TTSError) as exc_audio:
        generate_audio(None, "Transcript", "Target")
    assert exc_audio.value.code == "MISSING_REFERENCE_AUDIO"

    with pytest.raises(TTSError) as exc_ref_txt:
        generate_audio(io.BytesIO(ref_wav), "   ", "Target")
    assert exc_ref_txt.value.code == "MISSING_REFERENCE_TEXT"

    with pytest.raises(TTSError) as exc_target:
        generate_audio(io.BytesIO(ref_wav), "Transcript", "   ")
    assert exc_target.value.code == "INVALID_TARGET_TEXT"

    # 2. Space unavailable
    def offline_client(*_a, **_kw):
        raise httpx.ConnectError("Cannot connect to Hugging Face")

    monkeypatch.setattr("voice.huggingface_f5_service.Client", offline_client)
    with pytest.raises(TTSError) as exc_space:
        generate_audio(io.BytesIO(ref_wav), "Transcript", "Target")
    assert exc_space.value.code == "TTS_SPACE_UNAVAILABLE"

    # 3. ZeroGPU quota exhausted
    class QuotaJob:
        def result(self, timeout=None):
            raise AppError("You have exceeded your ZeroGPU quota for today.")

    class QuotaClient:
        def __init__(self, *_a, **_kw):
            pass

        def submit(self, **_kw):
            return QuotaJob()

    monkeypatch.setattr("voice.huggingface_f5_service.Client", QuotaClient)
    with pytest.raises(TTSError) as exc_quota:
        generate_audio(io.BytesIO(ref_wav), "Transcript", "Target")
    assert exc_quota.value.code == "TTS_QUOTA_EXCEEDED"
    assert exc_quota.value.status_code == 429

    # 4. GPU queue / allocation failure
    class QueueJob:
        def result(self, timeout=None):
            raise AppError("ZeroGPU queue is full / No GPU allocation available")

    class QueueClient:
        def __init__(self, *_a, **_kw):
            pass

        def submit(self, **_kw):
            return QueueJob()

    monkeypatch.setattr("voice.huggingface_f5_service.Client", QueueClient)
    with pytest.raises(TTSError) as exc_gpu:
        generate_audio(io.BytesIO(ref_wav), "Transcript", "Target")
    assert exc_gpu.value.code == "TTS_GPU_UNAVAILABLE"

    # 5. Network / job timeout triggers job.cancel()
    cancelled = {"called": False}

    class TimeoutJob:
        def result(self, timeout=None):
            assert timeout == 180.0
            raise TimeoutError("Timed out")

        def cancel(self):
            cancelled["called"] = True
            return True

    class TimeoutClient:
        def __init__(self, *_a, **_kw):
            pass

        def submit(self, **_kw):
            return TimeoutJob()

    monkeypatch.setattr("voice.huggingface_f5_service.Client", TimeoutClient)
    with pytest.raises(TTSError) as exc_to:
        generate_audio(io.BytesIO(ref_wav), "Transcript", "Target")
    assert exc_to.value.code == "TTS_TIMEOUT"
    assert cancelled["called"] is True

    # 6. Auth failure redacts HF_TOKEN
    class AuthFailClient:
        def __init__(self, *_a, **_kw):
            raise AuthenticationError("Invalid token hf_super_secret_token_value_12345 at C:\\secret\\dir")

    monkeypatch.setattr("voice.huggingface_f5_service.Client", AuthFailClient)
    with pytest.raises(TTSError) as exc_auth:
        generate_audio(io.BytesIO(ref_wav), "Transcript", "Target")
    assert exc_auth.value.code == "TTS_AUTH_ERROR"
    assert "hf_super_secret_token_value_12345" not in exc_auth.value.message
    assert "C:\\secret\\dir" not in exc_auth.value.message

    # 7. Invalid / empty WAV response & staged temp file cleanup
    staged_paths_seen = []

    class BadWavJob:
        def __init__(self, download_dir):
            self.download_dir = Path(download_dir)

        def result(self, timeout=None):
            bad_out = self.download_dir / "bad_out.wav"
            bad_out.write_bytes(b"NOT_A_WAV_FILE")
            return str(bad_out)

    class BadWavClient:
        def __init__(self, _src, download_files=None, **_kw):
            self.download_dir = download_files

        def submit(self, reference_audio=None, **_kw):
            staged_paths_seen.append(Path(reference_audio["path"]))
            assert staged_paths_seen[-1].is_file()
            return BadWavJob(self.download_dir)

    monkeypatch.setattr("voice.huggingface_f5_service.Client", BadWavClient)
    monkeypatch.setattr("voice.huggingface_f5_service.handle_file", lambda p: {"path": p})
    with pytest.raises(TTSError) as exc_bad:
        generate_audio(io.BytesIO(ref_wav), "Transcript", "Target")
    assert exc_bad.value.code == "TTS_INVALID_AUDIO"
    assert not staged_paths_seen[0].exists(), "Per-request temporary audio must be cleaned up"

    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "hf_super_secret_token_value_12345" not in combined_logs


@pytest.mark.django_db(transaction=True)
def test_dynamic_voice_input_a_b_a_forwards_exact_audio_and_transcript(
    isolated_media, settings, monkeypatch
):
    """TEST A -> TEST B -> TEST C: Verify exact audio A -> B -> A and transcripts on same target text."""
    _configure_hf_settings(settings)

    user = User.objects.create_user(email="dynamic_hf@example.com", password="StrongPassword!2026")
    project, _ = _seed_ready_project(user, with_voice=False, approved=True, single_slide=True)
    client = APIClient()
    client.force_authenticate(user=user)

    wav_a = _make_sample_wav_bytes(duration_frames=24000, sample_rate=24000, sample_pattern=b"\x11\x22")
    wav_b = _make_sample_wav_bytes(duration_frames=24000, sample_rate=24000, sample_pattern=b"\x33\x44")
    transcript_a = "Speaker Alpha speaks clearly about renewable microgrids."
    transcript_b = "Speaker Bravo speaks clearly about energy resilience."
    target_text = "Welcome to this overview of solar microgrid foundations."

    captured_calls = []

    class SpyGradioJob:
        def __init__(self, download_dir, out_wav):
            self.download_dir = Path(download_dir)
            self.out_wav = out_wav

        def result(self, timeout=None):
            out_path = self.download_dir / "generated.wav"
            out_path.write_bytes(self.out_wav)
            return str(out_path)

    class SpyGradioClient:
        def __init__(self, src, download_files=None, **_kw):
            assert src == "JOSHUACSE/voice-cloner-f5-tts"
            self.download_dir = download_files

        def submit(self, reference_audio=None, reference_text="", target_text="", api_name="", **_kw):
            assert api_name == "/generate"
            ref_path = Path(reference_audio["path"])
            captured_calls.append(
                {
                    "ref_path_name": ref_path.name,
                    "audio_bytes": ref_path.read_bytes(),
                    "reference_text": reference_text,
                    "target_text": target_text,
                }
            )
            return SpyGradioJob(
                self.download_dir,
                _make_sample_wav_bytes(sample_pattern=b"\x55\x66"),
            )

    monkeypatch.setattr("voice.huggingface_f5_service.Client", SpyGradioClient)
    monkeypatch.setattr("voice.huggingface_f5_service.handle_file", lambda p: {"path": p})

    # TEST A: Upload Voice A + Transcript A -> Generate
    up_a = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("voice_a.wav", wav_a, content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
            "reference_text": transcript_a,
        },
        format="multipart",
    )
    assert up_a.status_code == 201
    gen_a = client.post(f"/api/projects/{project.id}/narration/generate", {}, format="json")
    assert gen_a.status_code == 202
    assert gen_a.data["state"] == "COMPLETED"

    # TEST B: Upload Voice B + Transcript B -> Generate with SAME target sentence
    up_b = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("voice_b.wav", wav_b, content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
            "reference_text": transcript_b,
        },
        format="multipart",
    )
    assert up_b.status_code == 201
    gen_b = client.post(f"/api/projects/{project.id}/narration/generate", {}, format="json")
    assert gen_b.status_code == 202
    assert gen_b.data["state"] == "COMPLETED"

    # TEST C: Upload Voice A again + Transcript A -> Generate with SAME target sentence
    up_c = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("voice_a_again.wav", wav_a, content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
            "reference_text": transcript_a,
        },
        format="multipart",
    )
    assert up_c.status_code == 201
    gen_c = client.post(f"/api/projects/{project.id}/narration/generate", {}, format="json")
    assert gen_c.status_code == 202
    assert gen_c.data["state"] == "COMPLETED"

    assert len(captured_calls) == 3
    # Ensure per-request isolated temp filenames (never shared mutable names)
    assert len({c["ref_path_name"] for c in captured_calls}) == 3

    assert captured_calls[0]["audio_bytes"] == wav_a
    assert captured_calls[0]["reference_text"] == transcript_a
    assert captured_calls[0]["target_text"] == target_text

    assert captured_calls[1]["audio_bytes"] == wav_b
    assert captured_calls[1]["reference_text"] == transcript_b
    assert captured_calls[1]["target_text"] == target_text

    assert captured_calls[2]["audio_bytes"] == wav_a
    assert captured_calls[2]["reference_text"] == transcript_a
    assert captured_calls[2]["target_text"] == target_text


@pytest.mark.django_db(transaction=True)
def test_hf_f5_gates_consent_transcript_wav_storage_playback_history_and_delete(
    isolated_media, settings, monkeypatch
):
    _configure_hf_settings(settings)

    user = User.objects.create_user(email="hfflow@example.com", password="StrongPassword!2026")
    client = APIClient()
    client.force_authenticate(user=user)

    # 1. Draft unapproved -> blocked (400)
    unapproved_proj, _ = _seed_ready_project(user, with_voice=True, consent_confirmed=True, approved=False)
    assert client.post(f"/api/projects/{unapproved_proj.id}/narration/generate", {}, format="json").status_code == 400

    # 2. Missing voice reference or missing consent -> blocked (400)
    no_voice_proj, _ = _seed_ready_project(user, with_voice=False, approved=True)
    assert client.post(f"/api/projects/{no_voice_proj.id}/narration/generate", {}, format="json").status_code == 400

    no_consent_proj, _ = _seed_ready_project(user, with_voice=True, consent_confirmed=False, approved=True)
    assert client.post(f"/api/projects/{no_consent_proj.id}/narration/generate", {}, format="json").status_code == 400

    # 3. Missing reference_text -> blocked (400)
    no_ref_text_proj, _ = _seed_ready_project(
        user, with_voice=True, consent_confirmed=True, approved=True, reference_text=""
    )
    assert client.post(f"/api/projects/{no_ref_text_proj.id}/narration/generate", {}, format="json").status_code == 400

    # 4. Ready project -> save reference_text + generate WAV narration via Hugging Face F5-TTS
    project, profile = _seed_ready_project(
        user, with_voice=True, consent_confirmed=True, approved=True, reference_text=""
    )
    res_patch = client.patch(
        f"/api/projects/{project.id}/voice-profile",
        {"reference_text": "Exact speaker sample text"},
        format="json",
    )
    assert res_patch.status_code == 200
    assert res_patch.data["reference_text"] == "Exact speaker sample text"

    sample_wav = _make_sample_wav_bytes(sample_pattern=b"\x07\x08")
    hf_calls = []

    class FakeJob:
        def __init__(self, download_dir):
            self.download_dir = Path(download_dir)

        def result(self, timeout=None):
            out = self.download_dir / "out.wav"
            out.write_bytes(sample_wav)
            return str(out)

    class FakeClient:
        def __init__(self, *_a, download_files=None, **_kw):
            self.download_dir = download_files

        def submit(self, reference_audio=None, reference_text="", target_text="", api_name="", **_kw):
            hf_calls.append(
                {
                    "api_name": api_name,
                    "ref_len": Path(reference_audio["path"]).stat().st_size,
                    "reference_text": reference_text,
                    "target_text": target_text,
                }
            )
            return FakeJob(self.download_dir)

    monkeypatch.setattr("voice.huggingface_f5_service.Client", FakeClient)
    monkeypatch.setattr("voice.huggingface_f5_service.handle_file", lambda p: {"path": p})

    res_gen = client.post(f"/api/projects/{project.id}/narration/generate", {}, format="json")
    assert res_gen.status_code == 202
    assert res_gen.data["state"] == "COMPLETED"
    assert res_gen.data["progress_completed"] == 2
    assert res_gen.data["progress_total"] == 2
    assert len(hf_calls) == 2
    assert hf_calls[0]["api_name"] == "/generate"
    assert hf_calls[0]["reference_text"] == "Exact speaker sample text"

    # Generation history & AuditEvent updated
    latest_job_res = client.get(f"/api/projects/{project.id}/narration/jobs/latest")
    assert latest_job_res.status_code == 200
    assert latest_job_res.data["job"]["state"] == "COMPLETED"
    assert AuditEvent.objects.filter(project_id=project.id, action="NARRATION_AUDIO_GENERATED").exists()

    nar_list = client.get(f"/api/projects/{project.id}/narrations")
    assert nar_list.status_code == 200
    assert nar_list.data["tts_provider"] == "f5_tts"
    assert nar_list.data["ready_count"] == 2

    first_nar = nar_list.data["narrations"][0]
    n_obj = Narration.objects.get(id=first_nar["id"])
    assert n_obj.voice_profile_id == profile.id
    assert n_obj.audio_relative_path.endswith(".wav")
    assert get_storage_backend().exists(n_obj.audio_relative_path)

    # Authenticated playback & .wav download
    stream_res = client.get(f"/api/narrations/{n_obj.id}/audio")
    assert stream_res.status_code == 200
    assert stream_res["Cache-Control"] == "private, no-store"
    assert b"".join(stream_res.streaming_content) == sample_wav
    stream_res.close()

    dl_res = client.get(f"/api/narrations/{n_obj.id}/audio?download=1")
    assert dl_res.status_code == 200
    assert ".wav" in dl_res["Content-Disposition"]
    dl_res.close()

    # StorageDeleteError safety preserves DB record
    def broken_delete(_path):
        raise StorageDeleteError("disk error")

    monkeypatch.setattr(
        "voice.services.get_storage_backend",
        lambda: type("S", (), {"delete_file": staticmethod(broken_delete)})(),
    )
    fail_del = client.delete(f"/api/narrations/{n_obj.id}/audio")
    assert fail_del.status_code == 500
    n_obj.refresh_from_db()
    assert n_obj.audio_status == "READY"

    # Storage save failure sets job FAILED without exposing filesystem paths
    monkeypatch.undo()
    monkeypatch.setattr("voice.huggingface_f5_service.Client", FakeClient)
    monkeypatch.setattr("voice.huggingface_f5_service.handle_file", lambda p: {"path": p})
    real_storage = get_storage_backend()

    class BrokenSaveStorage:
        def exists(self, rel):
            return real_storage.exists(rel)

        def open_file(self, rel):
            return real_storage.open_file(rel)

        def save_bytes(self, _rel, _data):
            raise StorageError("disk full at C:\\private\\media")

    monkeypatch.setattr("voice.services.get_storage_backend", lambda: BrokenSaveStorage())
    fail_save = client.post(
        f"/api/projects/{project.id}/narration/generate",
        {"slide_id": str(n_obj.slide_id)},
        format="json",
    )
    assert fail_save.status_code == 202
    assert fail_save.data["state"] == "FAILED"
    assert fail_save.data["error_code"] == "STORAGE_SAVE_FAILED"
    assert "C:\\private\\media" not in fail_save.data["error_message"]


@pytest.mark.django_db(transaction=True)
def test_multi_user_voice_isolation_and_unauthorized_reference_blocked(
    isolated_media, settings, monkeypatch
):
    _configure_hf_settings(settings)

    user1 = User.objects.create_user(email="hfu1@example.com", password="StrongPassword!2026")
    user2 = User.objects.create_user(email="hfu2@example.com", password="StrongPassword!2026")

    wav_1 = _make_sample_wav_bytes(sample_pattern=b"\x10\x20")
    wav_2 = _make_sample_wav_bytes(sample_pattern=b"\x30\x40")

    proj1_a, prof1 = _seed_ready_project(
        user1,
        with_voice=True,
        approved=True,
        reference_text="User one voice transcript",
        wav_pattern=b"\x10\x20",
        single_slide=True,
    )
    proj1_b, _ = _seed_ready_project(user1, with_voice=False, approved=True, single_slide=True)
    proj2, prof2 = _seed_ready_project(
        user2,
        with_voice=True,
        approved=True,
        reference_text="User two voice transcript",
        wav_pattern=b"\x30\x40",
        single_slide=True,
    )

    c1 = APIClient()
    c1.force_authenticate(user=user1)
    c2 = APIClient()
    c2.force_authenticate(user=user2)

    # Cross-user voice reference selection / generation / audio download must return 404
    assert (
        c1.post(
            f"/api/projects/{proj1_b.id}/voice-reference/select",
            {"voice_profile_id": str(prof2.id)},
            format="json",
        ).status_code
        == 404
    )
    assert (
        c1.post(
            f"/api/projects/{proj1_b.id}/narration/generate",
            {"voice_profile_id": str(prof2.id)},
            format="json",
        ).status_code
        == 404
    )
    assert c1.get(f"/api/voice-profiles/{prof2.id}/audio").status_code == 404

    # Unauthenticated blocked
    anon = APIClient()
    assert anon.get(f"/api/projects/{proj1_a.id}/f5-tts/status").status_code in {401, 403}
    assert anon.post(f"/api/projects/{proj1_a.id}/narration/generate", {}, format="json").status_code in {401, 403}

    # User 1 selects their own authorized profile into proj1_b
    sel_res = c1.post(
        f"/api/projects/{proj1_b.id}/voice-reference/select",
        {"voice_profile_id": str(prof1.id), "consent_confirmed": True},
        format="json",
    )
    assert sel_res.status_code == 200

    sent_by_call = []

    class FakeJob:
        def __init__(self, download_dir):
            self.download_dir = Path(download_dir)

        def result(self, timeout=None):
            out = self.download_dir / "out.wav"
            out.write_bytes(_make_sample_wav_bytes(sample_pattern=b"\x77\x88"))
            return str(out)

    class FakeClient:
        def __init__(self, *_a, download_files=None, **_kw):
            self.download_dir = download_files

        def submit(self, reference_audio=None, reference_text="", **_kw):
            sent_by_call.append((Path(reference_audio["path"]).read_bytes(), reference_text))
            return FakeJob(self.download_dir)

    monkeypatch.setattr("voice.huggingface_f5_service.Client", FakeClient)
    monkeypatch.setattr("voice.huggingface_f5_service.handle_file", lambda p: {"path": p})

    assert c1.post(f"/api/projects/{proj1_b.id}/narration/generate", {}, format="json").status_code == 202
    assert c2.post(f"/api/projects/{proj2.id}/narration/generate", {}, format="json").status_code == 202

    assert len(sent_by_call) == 2
    assert sent_by_call[0] == (wav_1, "User one voice transcript")
    assert sent_by_call[1] == (wav_2, "User two voice transcript")


def test_speed_matcher_paces_fast_output_to_match_reference_voice(tmp_path):
    # Reference: 1.0s leading silence + 4.0s active tone for 40 spoken chars (~10 chars/sec)
    sample_rate = 24000
    silence_1s = b"\x00\x00" * sample_rate
    tone_4s = b"".join(
        struct.pack("<h", int(12000 * math.sin(2.0 * math.pi * 220.0 * i / sample_rate)))
        for i in range(sample_rate * 4)
    )
    ref_wav_path = tmp_path / "slow_ref.wav"
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(silence_1s + tone_4s)
    ref_wav_path.write_bytes(buf.getvalue())

    ref_text = "abcdefghij " * 4  # 40 alphanumeric chars
    target_text = "klmnopqrst " * 4  # 40 alphanumeric chars

    # Case 1: Fast synthetic output (2.0s for 40 chars = 20 chars/sec) -> slowed down
    fast_out_wav = _make_tone_wav_bytes(freq_hz=240.0, duration_seconds=2.0)
    paced_bytes = match_output_speed_to_reference(
        reference_audio_path=ref_wav_path,
        reference_text=ref_text,
        generated_wav_bytes=fast_out_wav,
        target_text=target_text,
        request_id="speed-test-1",
    )
    assert paced_bytes[:4] == b"RIFF"
    with wave.open(io.BytesIO(paced_bytes), "rb") as wf:
        paced_duration = wf.getnframes() / wf.getframerate()
    assert paced_duration > 2.6  # Slowed from 2.0s (clamped >= 0.72x -> ~2.77s)

    # Case 2: Already matching output (4.0s for 40 chars = 10 chars/sec) -> untouched
    matched_out_wav = _make_tone_wav_bytes(freq_hz=240.0, duration_seconds=4.0)
    untouched = match_output_speed_to_reference(
        reference_audio_path=ref_wav_path,
        reference_text=ref_text,
        generated_wav_bytes=matched_out_wav,
        target_text=target_text,
        request_id="speed-test-2",
    )
    assert untouched == matched_out_wav

    # Case 3: Silent DC fixture -> safely skipped without error
    silent_out = _make_sample_wav_bytes(duration_frames=2400, sample_pattern=b"\x01\x00")
    assert (
        match_output_speed_to_reference(
            reference_audio_path=ref_wav_path,
            reference_text=ref_text,
            generated_wav_bytes=silent_out,
            target_text=target_text,
            request_id="speed-test-3",
        )
        == silent_out
    )


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_HF_F5_TEST") != "1",
    reason="Optional live Hugging Face ZeroGPU test; set RUN_LIVE_HF_F5_TEST=1 to run against JOSHUACSE/voice-cloner-f5-tts.",
)
def test_live_huggingface_f5_tts_a_b_a_roundtrip():
    """Live test against JOSHUACSE/voice-cloner-f5-tts: Voice A -> Voice B -> Voice A on same target text."""
    voice_a = _make_tone_wav_bytes(freq_hz=220.0, duration_seconds=2.5)
    voice_b = _make_tone_wav_bytes(freq_hz=330.0, duration_seconds=2.5)
    target = "Hello from VoicePresenter AI."

    conn = check_connection()
    assert conn["connected"] is True
    assert conn["contract"]["endpoint"] == "/generate"

    out_a1 = generate_audio(io.BytesIO(voice_a), "Hello, this is voice alpha.", target, filename="voice_a.wav")
    out_b = generate_audio(io.BytesIO(voice_b), "Hello, this is voice bravo.", target, filename="voice_b.wav")
    out_a2 = generate_audio(io.BytesIO(voice_a), "Hello, this is voice alpha.", target, filename="voice_a.wav")

    for wav_out in (out_a1, out_b, out_a2):
        assert wav_out[:4] == b"RIFF"
        assert wav_out[8:12] == b"WAVE"
        assert len(wav_out) > 1000
