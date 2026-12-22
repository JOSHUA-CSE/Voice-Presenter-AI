from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.utils import timezone

from consent.models import VoiceConsentRecord
from content.models import Narration, ResearchSource, Slide
from jobs.models import GenerationJob
from projects.models import Project
from storage.models import RenderedFile
from uploads.models import VoiceProfile

User = get_user_model()


@pytest.mark.django_db
def test_mysql_nine_table_models_and_constraints():
    user = User.objects.create_user(email="schema@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Schema Verification",
        topic="Testing relational integrity in MySQL 8 InnoDB",
        output_format="PPT",
    )
    consent = VoiceConsentRecord.objects.create(
        user=user,
        project=project,
        authorization_type=VoiceConsentRecord.AuthorizationType.SELF_OWNED,
        consent_confirmed=True,
    )
    voice_profile = VoiceProfile.objects.create(
        user=user,
        project=project,
        consent_record=consent,
        audio_file=f"voice_references/{user.id}/{project.id}/sample.wav",
        mime_type="audio/wav",
        file_size_bytes=1024000,
        duration_seconds="35.50",
        sha256_checksum="a" * 64,
        expires_at=timezone.now() + timedelta(hours=24),
    )
    assert voice_profile.deleted_at is None

    slide = Slide.objects.create(
        project=project,
        draft_version=1,
        slide_order=1,
        slide_key="s01",
        layout=Slide.Layout.TITLE,
        title="Schema Verification",
        key_points_json=["Relational integrity", "InnoDB foreign keys"],
    )
    narration = Narration.objects.create(
        project=project,
        slide=slide,
        voice_profile=voice_profile,
        narration_text="Welcome to this presentation on schema verification.",
        estimated_duration_seconds="5.00",
    )
    source = ResearchSource.objects.create(
        project=project,
        draft_version=1,
        source_key="src_01",
        title="Official Django Docs",
        url="https://docs.djangoproject.com/",
        publisher="DSF",
        accessed_at=timezone.now(),
        supports_claim_ids_json=["c1"],
    )
    job = GenerationJob.objects.create(
        project=project,
        draft_version=1,
        task_type=GenerationJob.TaskType.CONTENT_GENERATION,
        state=GenerationJob.State.QUEUED,
    )
    rendered = RenderedFile.objects.create(
        project=project,
        generation_job=job,
        file_type=RenderedFile.FileType.PPTX,
        file=f"presentations/{user.id}/{project.id}/deck.pptx",
        mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        file_size_bytes=4096,
        sha256_checksum="b" * 64,
    )
    assert narration.slide == slide
    assert source.project == project
    assert rendered.project == project
    assert job.state == "QUEUED"

    # Unique (project, draft_version, slide_order) constraint
    with pytest.raises(IntegrityError):
        Slide.objects.create(
            project=project,
            draft_version=1,
            slide_order=1,
            slide_key="s02",
            title="Duplicate Order",
        )
