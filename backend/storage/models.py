import os
import uuid
from django.db import models


def rendered_file_upload_path(instance, filename: str) -> str:
    """Organize generated files privately under media/<category>/<user_id>/<project_id>/."""
    _, ext = os.path.splitext(filename or "")
    safe_ext = ext.lower()[:10] if ext else ""
    folder_map = {
        "VOICE_PREVIEW": "generated_audio",
        "SLIDE_AUDIO": "generated_audio",
        "PPTX": "presentations",
        "AUDIO_BUNDLE_ZIP": "presentations",
        "MP4": "videos",
        "SRT": "videos",
        "THUMBNAIL": "videos",
    }
    category = folder_map.get(instance.file_type, "temporary")
    return f"{category}/{instance.project.user_id}/{instance.project_id}/{uuid.uuid4().hex}{safe_ext}"


class RenderedFile(models.Model):
    """Metadata and private relative path for generated audio, PPTX, MP4, SRT, and thumbnails."""

    class FileType(models.TextChoices):
        VOICE_PREVIEW = "VOICE_PREVIEW", "Voice Preview Audio"
        SLIDE_AUDIO = "SLIDE_AUDIO", "Slide Narration Audio"
        PPTX = "PPTX", "PowerPoint Presentation"
        AUDIO_BUNDLE_ZIP = "AUDIO_BUNDLE_ZIP", "Companion Audio Bundle"
        MP4 = "MP4", "Narrated Video"
        SRT = "SRT", "Subtitles"
        THUMBNAIL = "THUMBNAIL", "Thumbnail Image"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="rendered_files",
    )
    generation_job = models.ForeignKey(
        "jobs.GenerationJob",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rendered_files",
    )
    file_type = models.CharField(max_length=32, choices=FileType.choices)
    slide_key = models.CharField(max_length=32, null=True, blank=True)
    file = models.FileField(upload_to=rendered_file_upload_path, max_length=255, unique=True)
    mime_type = models.CharField(max_length=128)
    file_size_bytes = models.BigIntegerField()
    duration_seconds = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    sha256_checksum = models.CharField(max_length=64)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "storage_renderedfile"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.file_type} ({self.id})"
