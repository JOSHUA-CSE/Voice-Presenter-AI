import uuid
from django.conf import settings
from django.db import models


class VoiceConsentRecord(models.Model):
    """Explicit affirmative authorization record for voice reference usage."""

    class AuthorizationType(models.TextChoices):
        SELF_OWNED = "self_owned", "User's own voice"
        DOCUMENTED_AUTHORIZATION = "documented_authorization", "Documented third-party authorization"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="voice_consent_records",
    )
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="voice_consent_records",
    )
    consent_text_version = models.CharField(max_length=32, default="v1.0-2026-11")
    authorization_type = models.CharField(
        max_length=32,
        choices=AuthorizationType.choices,
        default=AuthorizationType.SELF_OWNED,
    )
    provider = models.CharField(max_length=32, default="upload", db_index=True)
    disclosure_accepted = models.BooleanField(default=False)
    consent_confirmed = models.BooleanField(default=True)
    confirmed_at = models.DateTimeField(auto_now_add=True)
    ip_address_hash = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        db_table = "consent_voiceconsentrecord"
        ordering = ["-confirmed_at"]

    def __str__(self) -> str:
        return f"VoiceConsentRecord {self.authorization_type} ({self.consent_text_version})"
