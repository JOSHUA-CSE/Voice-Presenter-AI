import hashlib
from rest_framework.exceptions import ValidationError

from audit.services import log_audit_event
from .models import VoiceConsentRecord

CURRENT_CONSENT_TEXT_VERSION = "v1.0-2026-11"


def _hash_ip(remote_addr: str | None) -> str | None:
    if not remote_addr:
        return None
    return hashlib.sha256(remote_addr.encode("utf-8")).hexdigest()


def record_voice_consent(
    *,
    user,
    project,
    consent_confirmed,
    authorization_type: str,
    consent_text_version: str = CURRENT_CONSENT_TEXT_VERSION,
    remote_addr: str | None = None,
) -> VoiceConsentRecord:
    """Validate affirmative voice authorization and persist a VoiceConsentRecord."""
    confirmed = str(consent_confirmed).strip().lower() in {"true", "1", "yes", "on"}
    if not confirmed:
        raise ValidationError(
            {
                "consent_confirmed": (
                    "Explicit confirmation that you own the voice or have authorization is required."
                )
            }
        )

    allowed_types = {choice[0] for choice in VoiceConsentRecord.AuthorizationType.choices}
    if authorization_type not in allowed_types:
        raise ValidationError(
            {"authorization_type": "Authorization type must be 'self_owned' or 'documented_authorization'."}
        )

    record = VoiceConsentRecord.objects.create(
        user=user,
        project=project,
        consent_text_version=(consent_text_version or CURRENT_CONSENT_TEXT_VERSION)[:32],
        authorization_type=authorization_type,
        consent_confirmed=True,
        ip_address_hash=_hash_ip(remote_addr),
    )
    log_audit_event(
        user=user,
        project_id=project.id,
        action="CONSENT_CONFIRMED",
        metadata={
            "consent_record_id": str(record.id),
            "authorization_type": record.authorization_type,
            "consent_text_version": record.consent_text_version,
        },
    )
    return record


def require_valid_voice_consent(project) -> VoiceConsentRecord:
    """Gate helper ensuring future TTS/cloning workflows cannot proceed without active consent."""
    profile = (
        project.voice_profiles.select_related("consent_record")
        .filter(deleted_at__isnull=True)
        .order_by("-created_at")
        .first()
    )
    if not profile or not profile.consent_record or not profile.consent_record.consent_confirmed:
        raise ValidationError(
            {"consent": "A consented, active voice profile is required before voice synthesis."}
        )
    return profile.consent_record

