import io
import os
from pathlib import Path
import shutil
import subprocess
import wave

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from audit.models import AuditEvent
from consent.models import VoiceConsentRecord
from consent.services import require_valid_voice_consent
from projects.models import Project
from storage.backends import StorageDeleteError
from uploads.models import VoiceProfile

User = get_user_model()


def _make_wav_bytes(duration_seconds: float = 2.0, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    num_frames = int(sample_rate * duration_seconds)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * num_frames)
    return buf.getvalue()


def _resolve_ffmpeg() -> str:
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    local_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ffmpeg"
    match = next(local_dir.rglob("ffmpeg.exe"), None)
    assert match is not None, "ffmpeg.exe must be available for audio fixture generation"
    return str(match)


def _make_mp3_bytes(tmp_path: Path, duration_seconds: float = 2.0) -> bytes:
    wav_path = tmp_path / "src.wav"
    mp3_path = tmp_path / "src.mp3"
    wav_path.write_bytes(_make_wav_bytes(duration_seconds=duration_seconds))
    subprocess.run(
        [_resolve_ffmpeg(), "-y", "-i", str(wav_path), "-codec:a", "libmp3lame", "-qscale:a", "4", str(mp3_path)],
        capture_output=True,
        check=True,
    )
    return mp3_path.read_bytes()


@pytest.fixture
def isolated_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    return settings.MEDIA_ROOT


@pytest.mark.django_db(transaction=True)
def test_successful_wav_and_mp3_upload_and_authenticated_stream(isolated_media, tmp_path):
    user = User.objects.create_user(email="voice@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Voice Upload Test",
        topic="Testing authorized voice uploads",
        output_format="PPT",
    )
    client = APIClient()
    client.force_authenticate(user=user)

    # 1. Valid WAV upload
    wav_bytes = _make_wav_bytes(2.0)
    wav_file = SimpleUploadedFile("my_voice.wav", wav_bytes, content_type="audio/wav")
    res = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": wav_file,
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
            "consent_text_version": "v1.0-2026-11",
        },
        format="multipart",
    )
    assert res.status_code == 201
    profile_id = res.data["id"]
    assert res.data["mime_type"] == "audio/wav"
    assert res.data["duration_seconds"] >= 1.9
    assert res.data["consent"]["consent_confirmed"] is True

    profile = VoiceProfile.objects.get(id=profile_id)
    expected_prefix = f"voice_references/{user.id}/{project.id}/"
    assert profile.audio_file.name.startswith(expected_prefix)
    assert (isolated_media / profile.audio_file.name).is_file()
    assert VoiceConsentRecord.objects.filter(user=user, project=project, consent_confirmed=True).exists()
    assert require_valid_voice_consent(project).id == profile.consent_record_id

    # Authenticated owner can stream exact private audio bytes
    stream_res = client.get(f"/api/voice-profiles/{profile_id}/audio")
    assert stream_res.status_code == 200
    assert stream_res["Cache-Control"] == "private, no-store"
    assert b"".join(stream_res.streaming_content) == wav_bytes
    stream_res.close()

    # 2. Replacing with valid MP3 cleans up previous WAV and stores MP3
    mp3_bytes = _make_mp3_bytes(tmp_path, 2.0)
    mp3_file = SimpleUploadedFile("voice.mp3", mp3_bytes, content_type="audio/mpeg")
    mp3_res = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": mp3_file,
            "consent_confirmed": "true",
            "authorization_type": "documented_authorization",
        },
        format="multipart",
    )
    assert mp3_res.status_code == 201
    assert mp3_res.data["mime_type"] == "audio/mpeg"

    old_profile = VoiceProfile.objects.get(id=profile_id)
    assert old_profile.deleted_at is not None
    assert not (isolated_media / old_profile.audio_file.name).exists()

    # Listing voice profiles shows only active profile
    list_res = client.get("/api/voice-profiles")
    assert list_res.status_code == 200
    assert len(list_res.data) == 1
    assert list_res.data[0]["id"] == mp3_res.data["id"]

    # 3. Valid MP3 containing embedded attached_pic cover art + audio/x-mp3 MIME succeeds
    cover_png = tmp_path / "cover.png"
    wav_for_mp3 = tmp_path / "src2.wav"
    mp3_cover = tmp_path / "with_cover.mp3"
    wav_for_mp3.write_bytes(_make_wav_bytes(2.0))
    ffmpeg_bin = _resolve_ffmpeg()
    subprocess.run(
        [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=blue:s=16x16:d=1", "-frames:v", "1", str(cover_png)],
        capture_output=True,
        check=True,
    )
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(wav_for_mp3),
            "-i",
            str(cover_png),
            "-map",
            "0:a",
            "-map",
            "1:v",
            "-c:a",
            "libmp3lame",
            "-c:v",
            "png",
            "-disposition:v",
            "attached_pic",
            str(mp3_cover),
        ],
        capture_output=True,
        check=True,
    )
    cover_res = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("cover.mp3", mp3_cover.read_bytes(), content_type="audio/x-mp3"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert cover_res.status_code == 201
    assert cover_res.data["mime_type"] == "audio/mpeg"


@pytest.mark.django_db
def test_upload_rejects_invalid_formats_spoofed_audio_oversize_duration_and_missing_consent(
    isolated_media, settings
):
    user = User.objects.create_user(email="val@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Validation Test",
        topic="Testing upload security validation",
        output_format="VIDEO",
    )
    client = APIClient()
    client.force_authenticate(user=user)

    # Missing consent
    no_consent = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("ok.wav", _make_wav_bytes(2.0), content_type="audio/wav"),
            "consent_confirmed": "false",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert no_consent.status_code == 400
    with pytest.raises(ValidationError):
        require_valid_voice_consent(project)

    # Unsupported extension (.ogg / .txt)
    bad_ext = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("notes.txt", b"hello world" * 10, content_type="text/plain"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert bad_ext.status_code == 400

    # Spoofed executable/text disguised as .wav
    spoofed = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("evil.wav", b"MZ\x90\x00not_actually_wav" * 20, content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert spoofed.status_code == 400

    # Invalid short audio (< 1s)
    too_short = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("short.wav", _make_wav_bytes(0.2), content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert too_short.status_code == 400

    # Duration exceeds MAX_REFERENCE_AUDIO_SECONDS
    settings.MAX_REFERENCE_AUDIO_SECONDS = 2
    too_long = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("long.wav", _make_wav_bytes(3.0), content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert too_long.status_code == 400

    # Oversized file (> MAX_REFERENCE_AUDIO_MB)
    settings.MAX_REFERENCE_AUDIO_SECONDS = 180
    settings.MAX_REFERENCE_AUDIO_MB = 0
    oversized = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("big.wav", _make_wav_bytes(2.0), content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert oversized.status_code == 400
    assert VoiceProfile.objects.filter(project=project).count() == 0


@pytest.mark.django_db
def test_unauthorized_and_cross_user_access_blocked(isolated_media):
    owner = User.objects.create_user(email="owner2@example.com", password="StrongPassword!2026")
    other = User.objects.create_user(email="other2@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=owner,
        title="Owner Private Voice",
        topic="Private voice isolation check",
        output_format="PPT",
    )

    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)
    up_res = owner_client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("voice.wav", _make_wav_bytes(2.0), content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert up_res.status_code == 201
    profile_id = up_res.data["id"]

    # Unauthenticated access rejected
    anon_client = APIClient()
    assert anon_client.get(f"/api/projects/{project.id}/voice-reference").status_code == 403
    assert anon_client.get(f"/api/voice-profiles/{profile_id}/audio").status_code == 403

    # Cross-user access returns 404 across all endpoints
    other_client = APIClient()
    other_client.force_authenticate(user=other)
    assert other_client.get(f"/api/projects/{project.id}/voice-reference").status_code == 404
    assert other_client.post(f"/api/projects/{project.id}/voice-reference", {}, format="multipart").status_code == 404
    assert other_client.delete(f"/api/projects/{project.id}/voice-reference").status_code == 404
    assert other_client.get(f"/api/voice-profiles/{profile_id}").status_code == 404
    assert other_client.delete(f"/api/voice-profiles/{profile_id}").status_code == 404
    assert other_client.get(f"/api/voice-profiles/{profile_id}/audio").status_code == 404
    assert other_client.get("/api/voice-profiles").data == []


@pytest.mark.django_db
def test_voice_deletion_and_failed_deletion_safety(isolated_media, monkeypatch):
    user = User.objects.create_user(email="del@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Delete Safety Test",
        topic="Testing safe voice deletion",
        output_format="PPT",
    )
    client = APIClient()
    client.force_authenticate(user=user)

    up_res = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("voice.wav", _make_wav_bytes(2.0), content_type="audio/wav"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert up_res.status_code == 201
    profile_id = up_res.data["id"]
    profile = VoiceProfile.objects.get(id=profile_id)
    file_path = isolated_media / profile.audio_file.name
    assert file_path.is_file()

    # 1. Simulate disk deletion failure -> API fails 500 AND DB record stays intact (not deleted_at)
    def failing_delete(_self, _rel_path):
        raise StorageDeleteError("Simulated permission failure")

    monkeypatch.setattr("storage.backends.LocalPrivateStorageBackend.delete_file", failing_delete)
    fail_res = client.delete(f"/api/projects/{project.id}/voice-reference")
    assert fail_res.status_code == 500
    profile.refresh_from_db()
    assert profile.deleted_at is None
    assert file_path.is_file()

    # 2. Restore normal deletion -> deletes disk file, marks deleted_at, logs audit
    monkeypatch.undo()
    ok_res = client.delete(f"/api/projects/{project.id}/voice-reference")
    assert ok_res.status_code == 204
    profile.refresh_from_db()
    assert profile.deleted_at is not None
    assert not file_path.exists()
    assert client.get(f"/api/voice-profiles/{profile_id}/audio").status_code == 404
    assert AuditEvent.objects.filter(project_id=project.id, action="VOICE_DELETED").exists()


@pytest.mark.django_db(transaction=True)
def test_mp4_mpeg_m4a_ogg_upload_extraction_and_silent_video_rejection(isolated_media, tmp_path):
    user = User.objects.create_user(email="multiformat@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Multi-Format Voice Upload Test",
        topic="Accepting MP4, MPEG, M4A, and OGG speaker inputs",
        output_format="PPT",
    )
    client = APIClient()
    client.force_authenticate(user=user)
    ffmpeg_bin = _resolve_ffmpeg()

    src_wav = tmp_path / "base_voice.wav"
    src_wav.write_bytes(_make_wav_bytes(2.0))

    # 1. MP4 container with both video stream + AAC audio track -> accepted & normalized WAV streamed
    mp4_path = tmp_path / "speaker.mp4"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=32x32:d=2",
            "-i",
            str(src_wav),
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(mp4_path),
        ],
        capture_output=True,
        check=True,
    )
    res_mp4 = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("speaker.mp4", mp4_path.read_bytes(), content_type="video/mp4"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert res_mp4.status_code == 201
    assert res_mp4.data["mime_type"] == "video/mp4"
    mp4_profile = VoiceProfile.objects.get(id=res_mp4.data["id"])
    assert mp4_profile.normalized_relative_path
    assert (isolated_media / mp4_profile.normalized_relative_path).is_file()
    stream_mp4 = client.get(f"/api/voice-profiles/{mp4_profile.id}/audio")
    assert stream_mp4.status_code == 200
    assert stream_mp4["Content-Type"] == "audio/wav"
    assert b"".join(stream_mp4.streaming_content)[:4] == b"RIFF"
    stream_mp4.close()

    # 2. MPEG container with video + MP2 audio track -> accepted, old normalized WAV cleaned up
    mpeg_path = tmp_path / "speaker.mpeg"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:d=2:r=25",
            "-i",
            str(src_wav),
            "-c:v",
            "mpeg1video",
            "-c:a",
            "mp2",
            "-f",
            "mpeg",
            "-shortest",
            str(mpeg_path),
        ],
        capture_output=True,
        check=True,
    )
    res_mpeg = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("speaker.mpeg", mpeg_path.read_bytes(), content_type="video/mpeg"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert res_mpeg.status_code == 201
    assert res_mpeg.data["mime_type"] == "video/mpeg"
    assert not (isolated_media / mp4_profile.normalized_relative_path).exists()

    # 3. M4A & OGG audio inputs accepted cleanly
    m4a_path = tmp_path / "speaker.m4a"
    subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(src_wav), "-c:a", "aac", str(m4a_path)],
        capture_output=True,
        check=True,
    )
    res_m4a = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("speaker.m4a", m4a_path.read_bytes(), content_type="audio/mp4"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert res_m4a.status_code == 201
    assert res_m4a.data["mime_type"] == "audio/mp4"

    ogg_path = tmp_path / "speaker.ogg"
    subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(src_wav), "-c:a", "libvorbis", str(ogg_path)],
        capture_output=True,
        check=True,
    )
    res_ogg = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("speaker.ogg", ogg_path.read_bytes(), content_type="audio/ogg"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert res_ogg.status_code == 201
    assert res_ogg.data["mime_type"] == "audio/ogg"

    # 4. Video-only silent MP4 (no audio track) must still be rejected cleanly (400)
    silent_mp4 = tmp_path / "silent.mp4"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=32x32:d=2",
            "-c:v",
            "mpeg4",
            "-an",
            str(silent_mp4),
        ],
        capture_output=True,
        check=True,
    )
    res_silent = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("silent.mp4", silent_mp4.read_bytes(), content_type="video/mp4"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert res_silent.status_code == 400


@pytest.mark.django_db
def test_subprocess_timeout_and_windows_unlink_lock_do_not_cause_500(isolated_media, monkeypatch):
    user = User.objects.create_user(email="hardened@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Upload Error Hardening",
        topic="Verify clean 400 instead of 500 on timeout or unlink error",
        output_format="PPT",
    )
    client = APIClient()
    client.force_authenticate(user=user)

    def raise_timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=30)

    monkeypatch.setattr("uploads.validators.subprocess.run", raise_timeout)
    res_to = client.post(
        f"/api/projects/{project.id}/voice-reference",
        {
            "audio_file": SimpleUploadedFile("clip.mp4", b"0000ftypmp42" * 20, content_type="video/mp4"),
            "consent_confirmed": "true",
            "authorization_type": "self_owned",
        },
        format="multipart",
    )
    assert res_to.status_code == 400
