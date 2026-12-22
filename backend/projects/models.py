import uuid
from django.conf import settings
from django.db import models


class Project(models.Model):
    """Presentation project owned by an authenticated user matching DATABASE_DESIGN.md."""

    class Audience(models.TextChoices):
        GENERAL = "general", "General Audience"
        BEGINNER = "beginner", "Beginner"
        STUDENT = "student", "Student"
        PROFESSIONAL = "professional", "Professional"
        EXPERT = "expert", "Expert"

    class Style(models.TextChoices):
        EDUCATIONAL = "educational", "Educational"
        PROFESSIONAL = "professional", "Professional / Executive"
        TECHNICAL = "technical", "Technical Deep-Dive"
        SIMPLE = "simple", "Simple & Conversational"
        STORYTELLING = "storytelling", "Narrative / Storytelling"

    class OutputFormat(models.TextChoices):
        PPT = "PPT", "PowerPoint (.pptx)"
        VIDEO = "VIDEO", "Narrated Video (.mp4)"

    class Theme(models.TextChoices):
        EXECUTIVE_SLATE = "executive_slate", "Executive Slate"
        ACADEMIC_LIGHT = "academic_light", "Academic Light"
        MODERN_TEAL = "modern_teal", "Modern Teal"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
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

    class ApprovalStatus(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        APPROVED = "APPROVED", "Approved"
        CHANGES_REQUESTED = "CHANGES_REQUESTED", "Changes Requested"

    class TtsVoiceMode(models.TextChoices):
        F5_TTS = "F5_TTS", "F5-TTS Voice Cloning"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="projects",
    )
    title = models.CharField(max_length=255)
    topic = models.TextField()
    language = models.CharField(max_length=16, default="en")
    audience = models.CharField(max_length=32, choices=Audience.choices, default=Audience.GENERAL)
    style = models.CharField(max_length=32, choices=Style.choices, default=Style.EDUCATIONAL)
    target_duration_seconds = models.PositiveIntegerField(default=300)
    requested_slide_count = models.PositiveSmallIntegerField(null=True, blank=True)
    additional_instructions = models.TextField(blank=True, default="")
    output_format = models.CharField(max_length=16, choices=OutputFormat.choices, default=OutputFormat.PPT)
    theme = models.CharField(max_length=32, choices=Theme.choices, default=Theme.EXECUTIVE_SLATE)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.DRAFT, db_index=True)
    approval_status = models.CharField(
        max_length=32,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.DRAFT,
        db_index=True,
    )
    active_draft_version = models.PositiveIntegerField(default=1)
    approved_version = models.PositiveIntegerField(null=True, blank=True)
    draft_approved_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True, default="")
    learning_objectives_json = models.JSONField(default=list, blank=True)
    quality_checks_json = models.JSONField(default=list, blank=True)
    tts_provider = models.CharField(max_length=32, blank=True, default="f5_tts")
    tts_voice_mode = models.CharField(
        max_length=16,
        choices=TtsVoiceMode.choices,
        default=TtsVoiceMode.F5_TTS,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "projects_project"
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.output_format})"
