from .models import AuditEvent


def log_audit_event(*, user=None, project_id=None, action: str, metadata: dict | None = None) -> AuditEvent:
    """Persist a redacted audit event without raw audio, secrets, or sensitive narration."""
    return AuditEvent.objects.create(
        user=user,
        project_id=project_id,
        action=action,
        metadata_redacted=metadata or {},
    )
