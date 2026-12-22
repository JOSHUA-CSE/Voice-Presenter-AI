import uuid
from django.db import models


class Slide(models.Model):
    """Structured, versioned presentation slide generated from topic and research."""

    class Layout(models.TextChoices):
        TITLE = "title", "Title"
        OBJECTIVES = "objectives", "Objectives"
        BULLETS = "bullets", "Bullets"
        COMPARISON = "comparison", "Comparison"
        PROCESS = "process", "Process"
        CHART = "chart", "Chart"
        SUMMARY = "summary", "Summary"
        REFERENCES = "references", "References"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="slides",
    )
    draft_version = models.PositiveIntegerField(default=1)
    slide_order = models.PositiveSmallIntegerField()
    slide_key = models.CharField(max_length=32)
    layout = models.CharField(max_length=32, choices=Layout.choices, default=Layout.BULLETS)
    title = models.CharField(max_length=255)
    key_points_json = models.JSONField(default=list)
    explanation = models.TextField(blank=True, default="")
    visual_brief = models.TextField(blank=True, default="")
    source_keys_json = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_slide"
        ordering = ["draft_version", "slide_order"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "draft_version", "slide_order"],
                name="uniq_project_version_slide_order",
            )
        ]

    def __str__(self) -> str:
        return f"Slide {self.slide_key} v{self.draft_version} (project={self.project_id})"


class Narration(models.Model):
    """Per-slide narration script, approval flag, and synthesized audio path."""

    class AudioStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        GENERATING = "GENERATING", "Generating"
        READY = "READY", "Ready"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="narrations",
    )
    slide = models.OneToOneField(
        Slide,
        on_delete=models.CASCADE,
        related_name="narration",
    )
    voice_profile = models.ForeignKey(
        "uploads.VoiceProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="narrations",
    )
    narration_text = models.TextField()
    estimated_duration_seconds = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    actual_audio_duration_seconds = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    audio_relative_path = models.CharField(max_length=512, null=True, blank=True)
    audio_status = models.CharField(
        max_length=32,
        choices=AudioStatus.choices,
        default=AudioStatus.PENDING,
        db_index=True,
    )
    audio_mime_type = models.CharField(max_length=64, null=True, blank=True)
    audio_file_size_bytes = models.BigIntegerField(null=True, blank=True)
    audio_error_code = models.CharField(max_length=64, null=True, blank=True)
    audio_error_message = models.CharField(max_length=500, null=True, blank=True)
    audio_generated_at = models.DateTimeField(null=True, blank=True)
    audio_voice_source = models.CharField(max_length=16, blank=True, default="")
    audio_voice_label = models.CharField(max_length=255, blank=True, default="")
    is_approved = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_narration"
        ordering = ["slide__slide_order"]

    def __str__(self) -> str:
        return f"Narration for {self.slide.slide_key} (approved={self.is_approved})"


class ResearchSource(models.Model):
    """Traceable research source retrieved from Tavily supporting factual claims."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="research_sources",
    )
    draft_version = models.PositiveIntegerField(default=1)
    source_key = models.CharField(max_length=32)
    title = models.CharField(max_length=500)
    url = models.TextField()
    publisher = models.CharField(max_length=255, blank=True, default="")
    snippet = models.TextField(blank=True, default="")
    accessed_at = models.DateTimeField()
    supports_claim_ids_json = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "content_researchsource"
        ordering = ["draft_version", "source_key"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "draft_version", "source_key"],
                name="uniq_project_version_source_key",
            )
        ]

    def __str__(self) -> str:
        return f"{self.source_key}: {self.title[:60]}"
