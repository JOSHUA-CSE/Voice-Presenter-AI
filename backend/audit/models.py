import uuid
from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """Redacted security, consent, and deletion audit trail matching DATABASE_DESIGN.md."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    # Stored as raw UUID so audit history survives project deletion without retaining biometric data
    project_id = models.UUIDField(null=True, blank=True, db_index=True)
    action = models.CharField(max_length=64, db_index=True)
    metadata_redacted = models.JSONField(default=dict, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "audit_auditevent"
        ordering = ["-timestamp"]

    def __str__(self) -> str:
        return f"{self.action} ({self.timestamp.isoformat()})"
