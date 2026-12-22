from datetime import timedelta
import logging
import os
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from audit.services import log_audit_event
from consent.services import record_voice_consent
from storage.backends import StorageDeleteError, get_storage_backend
from .models import VoiceProfile
from .validators import validate_voice_upload

logger = logging.getLogger(__name__)


class FileDeletionFailed(APIException):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Could not delete the stored voice recording file. Database record was preserved."
    default_code = "STORAGE_DELETE_FAILED"


def delete_voice_profile(profile: VoiceProfile, *, user, reason: str = "user_requested") -> None:
    """Delete physical audio files first, then mark VoiceProfile deleted in MySQL."""
    storage = get_storage_backend()
    paths_to_delete = [
        profile.audio_file.name if profile.audio_file else "",
        profile.normalized_relative_path or "",
    ]
    try:
        for rel_path in paths_to_delete:
            if rel_path:
                storage.delete_file(rel_path)
    except StorageDeleteError as exc:
        logger.error("Failed to delete voice file for profile %s: %s", profile.id, exc)
        raise FileDeletionFailed() from exc

    profile.deleted_at = timezone.now()
    profile.save(update_fields=["deleted_at"])

    log_audit_event(
        user=user,
        project_id=profile.project_id,
        action="VOICE_DELETED",
        metadata={"voice_profile_id": str(profile.id), "reason": reason},
    )


def delete_project_media_files(project) -> None:
    """Clean up all local voice and rendered files belonging to a project before deletion."""
    storage = get_storage_backend()
    for profile in project.voice_profiles.filter(deleted_at__isnull=True):
        if profile.audio_file:
            storage.delete_file(profile.audio_file.name)
        if profile.normalized_relative_path:
            storage.delete_file(profile.normalized_relative_path)

    for rendered in project.rendered_files.filter(deleted_at__isnull=True):
        if rendered.file:
            storage.delete_file(rendered.file.name)


@transaction.atomic
def upload_voice_profile(
    *,
    user,
    project,
    uploaded_file,
    consent_confirmed,
    authorization_type: str,
    consent_text_version: str,
    reference_text: str = "",
    remote_addr: str | None = None,
) -> VoiceProfile:
    """Record explicit consent, validate MP3/WAV audio, and store privately under media/voice_references/."""
    # Step 1: Validate consent first so unauthorized uploads are rejected immediately
    consent_record = record_voice_consent(
        user=user,
        project=project,
        consent_confirmed=consent_confirmed,
        authorization_type=authorization_type,
        consent_text_version=consent_text_version,
        remote_addr=remote_addr,
    )

    # Step 2: Strictly validate extension, size, MIME, magic bytes, and ffprobe stream/duration
    meta = validate_voice_upload(uploaded_file, user_id=user.id, project_id=project.id)

    # Step 3: Retire any existing active voice profile for this project
    existing_profiles = project.voice_profiles.filter(deleted_at__isnull=True)
    for old_profile in existing_profiles:
        delete_voice_profile(old_profile, user=user, reason="replaced_by_new_upload")

    retention_hours = getattr(user, "retention_hours", None) or settings.VOICE_REFERENCE_RETENTION_HOURS
    expires_at = timezone.now() + timedelta(hours=retention_hours)

    normalized_rel_path = None
    if meta.normalized_wav_bytes:
        normalized_rel_path = f"voice_references/{user.id}/{project.id}/{uuid.uuid4().hex}_audio.wav"
        get_storage_backend().save_bytes(normalized_rel_path, meta.normalized_wav_bytes)

    cleaned_ref_text = (reference_text or "").strip()[:2000]
    profile = VoiceProfile(
        user=user,
        project=project,
        consent_record=consent_record,
        normalized_relative_path=normalized_rel_path,
        reference_text=cleaned_ref_text,
        mime_type=meta.canonical_mime_type,
        file_size_bytes=meta.file_size_bytes,
        duration_seconds=meta.duration_seconds,
        sha256_checksum=meta.sha256_checksum,
        expires_at=expires_at,
    )
    # FileField uses voice_reference_upload_path -> voice_references/<user_id>/<project_id>/<uuid><ext>
    profile.audio_file.save(f"reference{meta.extension}", ContentFile(meta.raw_bytes), save=False)
    profile.save()

    log_audit_event(
        user=user,
        project_id=project.id,
        action="VOICE_UPLOADED",
        metadata={
            "voice_profile_id": str(profile.id),
            "mime_type": profile.mime_type,
            "duration_seconds": float(profile.duration_seconds),
            "file_size_bytes": profile.file_size_bytes,
        },
    )
    return profile


@transaction.atomic
def select_existing_voice_profile(
    *,
    user,
    project,
    source_profile_id,
    consent_confirmed=True,
    reference_text: str | None = None,
    remote_addr: str | None = None,
) -> VoiceProfile:
    """Attach a copy of an existing owned, consented VoiceProfile to the target project."""
    source = (
        VoiceProfile.objects.select_related("consent_record", "project")
        .filter(id=source_profile_id, user=user, deleted_at__isnull=True)
        .first()
    )
    if not source:
        raise Http404("Authorized voice profile not found.")
    if not source.consent_record or not source.consent_record.consent_confirmed:
        raise ValidationError({"consent": "Selected voice profile does not have valid consent."})

    consent_record = record_voice_consent(
        user=user,
        project=project,
        consent_confirmed=consent_confirmed,
        authorization_type=source.consent_record.authorization_type,
        consent_text_version=source.consent_record.consent_text_version,
        remote_addr=remote_addr,
    )

    storage = get_storage_backend()
    if not source.audio_file or not source.audio_file.name:
        raise ValidationError({"voice_profile": "Selected voice profile audio file is missing."})
    try:
        with storage.open_file(source.audio_file.name) as handle:
            raw_bytes = handle.read()
    except FileNotFoundError as exc:
        raise ValidationError({"voice_profile": "Selected voice profile audio file could not be read."}) from exc

    normalized_rel_path = None
    if source.normalized_relative_path:
        try:
            with storage.open_file(source.normalized_relative_path) as norm_handle:
                norm_bytes = norm_handle.read()
            normalized_rel_path = f"voice_references/{user.id}/{project.id}/{uuid.uuid4().hex}_audio.wav"
            storage.save_bytes(normalized_rel_path, norm_bytes)
        except FileNotFoundError:
            normalized_rel_path = None

    if source.project_id != project.id:
        for old_profile in project.voice_profiles.filter(deleted_at__isnull=True):
            delete_voice_profile(old_profile, user=user, reason="replaced_by_selected_profile")
    else:
        for old_profile in project.voice_profiles.filter(deleted_at__isnull=True).exclude(id=source.id):
            delete_voice_profile(old_profile, user=user, reason="replaced_by_selected_profile")
        if reference_text is not None:
            source.reference_text = (reference_text or "").strip()[:2000]
            source.consent_record = consent_record
            source.save(update_fields=["reference_text", "consent_record"])
        return source

    _, ext = os.path.splitext(source.audio_file.name or "")
    safe_ext = ext.lower()[:10] if ext else ".wav"
    retention_hours = getattr(user, "retention_hours", None) or settings.VOICE_REFERENCE_RETENTION_HOURS
    expires_at = timezone.now() + timedelta(hours=retention_hours)
    resolved_ref_text = (
        (reference_text or "").strip()[:2000]
        if reference_text is not None
        else (source.reference_text or "").strip()[:2000]
    )

    profile = VoiceProfile(
        user=user,
        project=project,
        consent_record=consent_record,
        normalized_relative_path=normalized_rel_path,
        reference_text=resolved_ref_text,
        mime_type=source.mime_type,
        file_size_bytes=source.file_size_bytes,
        duration_seconds=source.duration_seconds,
        sha256_checksum=source.sha256_checksum,
        expires_at=expires_at,
    )
    profile.audio_file.save(f"reference{safe_ext}", ContentFile(raw_bytes), save=False)
    profile.save()

    log_audit_event(
        user=user,
        project_id=project.id,
        action="VOICE_SELECTED",
        metadata={
            "voice_profile_id": str(profile.id),
            "source_voice_profile_id": str(source.id),
            "mime_type": profile.mime_type,
        },
    )
    return profile

