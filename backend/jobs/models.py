import uuid
from django.db import models


class GenerationJob(models.Model):
    """Asynchronous job tracking and state machine matching DATABASE_DESIGN.md."""

    class TaskType(models.TextChoices):
        CONTENT_GENERATION = "CONTENT_GENERATION", "Content Generation"
        VOICE_PREVIEW = "VOICE_PREVIEW", "Voice Preview"
        VOICE_NARRATION = "VOICE_NARRATION", "Voice Narration Generation"
        FINAL_OUTPUT = "FINAL_OUTPUT", "Final Output"

    class State(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        VALIDATING = "VALIDATING", "Validating"
        RESEARCHING = "RESEARCHING", "Researching"
        DRAFTING = "DRAFTING", "Drafting"
        AWAITING_USER_REVIEW = "AWAITING_USER_REVIEW", "Awaiting User Review"
        GENERATING_VOICE = "GENERATING_VOICE", "Generating Voice"
        RENDERING_PPT = "RENDERING_PPT", "Rendering PPT"
        RENDERING_VIDEO = "RENDERING_VIDEO", "Rendering Video"
        VALIDATING_OUTPUT = "VALIDATING_OUTPUT", "Validating Output"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="generation_jobs",
    )
    draft_version = models.PositiveIntegerField(null=True, blank=True)
    task_type = models.CharField(max_length=32, choices=TaskType.choices)
    state = models.CharField(max_length=32, choices=State.choices, default=State.QUEUED, db_index=True)
    progress_stage = models.CharField(max_length=128, blank=True, default="")
    progress_completed = models.PositiveIntegerField(default=0)
    progress_total = models.PositiveIntegerField(default=0)
    worker_task_id = models.CharField(max_length=255, null=True, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=128, unique=True, null=True, blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=64, null=True, blank=True)
    error_message = models.CharField(max_length=500, null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "jobs_generationjob"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Job {self.id} [{self.task_type}:{self.state}]"
