from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ["action", "user", "project_id", "timestamp"]
    list_filter = ["action"]
    readonly_fields = ["id", "user", "project_id", "action", "metadata_redacted", "timestamp"]
