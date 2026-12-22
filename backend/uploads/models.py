import os
import uuid
from django.conf import settings
from django.db import models


def voice_reference_upload_path(instance, filename: str) -> str:
    """Store uploaded voice files privately by user_id/project_id with a random UUID."""
    _, ext = os.path.splitext(filename or "")
    safe_ext = ext.lower()[:10] if ext else ".wav"
    return f"voice_references/{instance.user_id}/{instance.project_id}/{uuid.uuid4().hex}{safe_ext}"


class VoiceProfile(models.Model):
    """Metadata and private storage path for an authorized voice reference recording.

    Non-negotiable invariant: This reference is used solely for speaker conditioning,
    never for speech-to-text, transcription, or content generation.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="voice_profiles",
    )
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="voice_profiles",
    )
    consent_record = models.ForeignKey(
        "consent.VoiceConsentRecord",
        on_delete=models.RESTRICT,
        related_name="voice_profiles",
    )
    audio_file = models.FileField(upload_to=voice_reference_upload_path, max_length=255, unique=True)
    normalized_relative_path = models.CharField(max_length=512, null=True, blank=True)
    reference_text = models.TextField(blank=True, default="")
    mime_type = models.CharField(max_length=64)
    file_size_bytes = models.BigIntegerField()
    duration_seconds = models.DecimalField(max_digits=8, decimal_places=2)
    sha256_checksum = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "uploads_voiceprofile"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"VoiceProfile {self.id} (project={self.project_id})"
