import hashlib
import logging
from pathlib import Path
import re
import tempfile
import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from audit.services import log_audit_event
from consent.services import require_valid_voice_consent
from content.models import Narration
from content.schemas import estimate_narration_seconds
from content.services import require_approved_presentation_draft
from jobs.models import GenerationJob
from projects.models import Project
from storage.backends import StorageDeleteError, StorageError, get_storage_backend
from storage.models import RenderedFile
from voice.huggingface_f5_service import TTSError, require_hf_f5_config
from voice.services import (
    _measure_generated_audio_duration,
    _require_ready_f5_voice_reference,
    _resolve_reference_audio_spec,
    get_active_voice_profile,
)
from voice.tts_adapter import get_tts_adapter
from .video.renderer import VideoRenderError, render_narrated_video

logger = logging.getLogger(__name__)


def _safe_slug(text: str, fallback: str = "presentation") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (slug[:60] or fallback)


def _format_size_label(num_bytes: int | None) -> str:
    if not num_bytes:
        return "—"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def create_final_output_job(
    *,
    user,
    project: Project,
    idempotency_key: str | None = None,
) -> tuple[GenerationJob, bool]:
    """Validate script approval, consent, and audio readiness before queueing unified MP4 video rendering."""
    approved_version = require_approved_presentation_draft(project)
    require_valid_voice_consent(project)
    profile = get_active_voice_profile(project)
    if not profile or profile.user_id != user.id:
        raise ValidationError(
            {"voice_profile": "An active uploaded voice recording owned by you is required."}
        )

    cleaned_key = (idempotency_key or "").strip() or None
    if cleaned_key:
        existing = GenerationJob.objects.filter(project=project, idempotency_key=cleaned_key).first()
        if existing:
            return existing, False

    narrations = list(
        Narration.objects.select_related("slide")
        .filter(project=project, slide__draft_version=approved_version, is_approved=True)
        .order_by("slide__slide_order")
    )
    if not narrations:
        raise ValidationError({"narration": "No approved slide narrations found to render."})

    storage = get_storage_backend()
    missing_audio = any(
        not n.audio_relative_path
        or n.audio_status != Narration.AudioStatus.READY
        or not storage.exists(n.audio_relative_path)
        for n in narrations
    )
    if missing_audio:
        _require_ready_f5_voice_reference(project, user=user, check_storage=True)
        require_hf_f5_config()

    with transaction.atomic():
        job = GenerationJob.objects.create(
            project=project,
            draft_version=approved_version,
            task_type=GenerationJob.TaskType.FINAL_OUTPUT,
            state=GenerationJob.State.QUEUED,
            progress_stage="Queued for narrated MP4 video rendering",
            progress_completed=0,
            progress_total=len(narrations) + 1,
            worker_task_id=uuid.uuid4().hex,
            idempotency_key=cleaned_key,
        )
        project.status = Project.Status.QUEUED
        project.save(update_fields=["status", "updated_at"])

    return job, True


def execute_final_output_job(job_id, *, request_id: str | None = None) -> GenerationJob:
    """Render a unified 16:9 narrated MP4 video combining slides and exact per-slide F5-TTS voice output."""
    req_id = request_id or uuid.uuid4().hex[:12]
    job = GenerationJob.objects.select_related("project", "project__user").get(id=job_id)
    project = job.project
    user = project.user

    def _is_cancelled() -> bool:
        job.refresh_from_db(fields=["state"])
        return job.state == GenerationJob.State.CANCELLED

    job.started_at = timezone.now()
    job.state = GenerationJob.State.VALIDATING
    job.progress_stage = "Validating approved slides, voice consent, and audio tracks"
    job.save(update_fields=["started_at", "state", "progress_stage"])
    project.status = Project.Status.VALIDATING
    project.save(update_fields=["status", "updated_at"])

    try:
        approved_version = require_approved_presentation_draft(project)
        if job.draft_version and approved_version != job.draft_version:
            raise ValidationError({"approval": "Presentation approval version changed before rendering completed."})

        require_valid_voice_consent(project)
        profile = get_active_voice_profile(project)
        if not profile or profile.user_id != user.id:
            raise ValidationError({"voice_profile": "Active voice profile owned by user is required."})

        narrations = list(
            Narration.objects.select_related("slide")
            .filter(project=project, slide__draft_version=approved_version, is_approved=True)
            .order_by("slide__slide_order")
        )
        if not narrations:
            raise ValidationError({"narration": "No approved slide narrations available for video rendering."})

        storage = get_storage_backend()

        # Synthesize any missing slide audio tracks on demand (reusing existing READY WAVs)
        missing_narrations = [
            n
            for n in narrations
            if not n.audio_relative_path
            or n.audio_status != Narration.AudioStatus.READY
            or not storage.exists(n.audio_relative_path)
        ]
        if missing_narrations:
            _, ref_rel_path, ref_filename, ref_mime, ref_text = _require_ready_f5_voice_reference(
                project,
                user=user,
                check_storage=True,
            )
            tts = get_tts_adapter("f5_tts")
            job.state = GenerationJob.State.GENERATING_VOICE
            job.progress_stage = f"Synthesizing {len(missing_narrations)} missing slide narration(s)"
            job.save(update_fields=["state", "progress_stage"])
            project.status = Project.Status.GENERATING_VOICE
            project.save(update_fields=["status", "updated_at"])

            for narration in missing_narrations:
                if _is_cancelled():
                    return job
                slide = narration.slide
                job.progress_stage = f"Synthesizing Slide {slide.slide_order}: {slide.title[:45]}"
                job.save(update_fields=["progress_stage"])

                with storage.open_file(ref_rel_path) as ref_audio_file:
                    synth = tts.synthesize_speech(
                        text=narration.narration_text,
                        reference_audio=ref_audio_file,
                        reference_text=ref_text,
                        filename=ref_filename,
                        content_type=ref_mime,
                        request_id=f"{req_id}-s{slide.slide_order}",
                    )
                rel_audio_path = (
                    f"generated_audio/{user.id}/{project.id}/v{approved_version}/"
                    f"{slide.slide_key}_{uuid.uuid4().hex[:12]}{synth.extension}"
                )
                abs_audio_path = storage.save_bytes(rel_audio_path, synth.audio_bytes)
                est_fallback = float(
                    narration.estimated_duration_seconds or estimate_narration_seconds(narration.narration_text)
                )
                actual_dur = _measure_generated_audio_duration(abs_audio_path, fallback_seconds=est_fallback)

                narration.voice_profile = profile
                narration.audio_relative_path = rel_audio_path
                narration.audio_mime_type = synth.mime_type
                narration.audio_file_size_bytes = len(synth.audio_bytes)
                narration.actual_audio_duration_seconds = actual_dur
                narration.audio_status = Narration.AudioStatus.READY
                narration.audio_error_code = None
                narration.audio_error_message = None
                narration.audio_generated_at = timezone.now()
                narration.audio_voice_source = Project.TtsVoiceMode.F5_TTS
                narration.audio_voice_label = "F5-TTS Voice Cloning"
                narration.save(
                    update_fields=[
                        "voice_profile",
                        "audio_relative_path",
                        "audio_mime_type",
                        "audio_file_size_bytes",
                        "actual_audio_duration_seconds",
                        "audio_status",
                        "audio_error_code",
                        "audio_error_message",
                        "audio_generated_at",
                        "audio_voice_source",
                        "audio_voice_label",
                        "updated_at",
                    ]
                )

        if _is_cancelled():
            return job

        job.state = GenerationJob.State.RENDERING_VIDEO
        job.progress_total = len(narrations) + 1
        job.progress_completed = 0
        job.progress_stage = f"Rendering synchronized video for {len(narrations)} slide(s)"
        job.save(update_fields=["state", "progress_total", "progress_completed", "progress_stage"])
        project.status = Project.Status.RENDERING_VIDEO
        project.save(update_fields=["status", "updated_at"])

        with tempfile.TemporaryDirectory(prefix=f"vp_video_{req_id}_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            slides_with_audio: list[tuple[object, Path]] = []

            for idx, narration in enumerate(narrations, start=1):
                local_audio = tmp_dir / f"nar_{idx:03d}.wav"
                with storage.open_file(narration.audio_relative_path) as src_f:
                    local_audio.write_bytes(src_f.read())
                slides_with_audio.append((narration.slide, local_audio))

            out_mp4_tmp = tmp_dir / "final_presentation.mp4"

            def _on_slide(done_idx: int, total_cnt: int, slide_obj) -> None:
                job.progress_completed = done_idx
                job.progress_stage = f"Rendered Slide {done_idx}/{total_cnt}: {slide_obj.title[:45]}"
                job.save(update_fields=["progress_completed", "progress_stage"])

            render_meta = render_narrated_video(
                slides_with_audio=slides_with_audio,
                theme=project.theme,
                project_title=project.title,
                output_mp4_path=out_mp4_tmp,
                work_dir=tmp_dir / "work",
                on_slide_progress=_on_slide,
            )

            if _is_cancelled():
                return job

            job.state = GenerationJob.State.VALIDATING_OUTPUT
            job.progress_stage = "Validating and saving final MP4 video"
            job.save(update_fields=["state", "progress_stage"])
            project.status = Project.Status.VALIDATING_OUTPUT
            project.save(update_fields=["status", "updated_at"])

            mp4_bytes = out_mp4_tmp.read_bytes()

        checksum = hashlib.sha256(mp4_bytes).hexdigest()
        slug = _safe_slug(project.title)
        rel_video_path = (
            f"videos/{user.id}/{project.id}/v{approved_version}/{slug}_{uuid.uuid4().hex[:10]}.mp4"
        )
        storage.save_bytes(rel_video_path, mp4_bytes)

        old_files = list(
            RenderedFile.objects.filter(
                project=project,
                file_type=RenderedFile.FileType.MP4,
                deleted_at__isnull=True,
            )
        )
        with transaction.atomic():
            now = timezone.now()
            for old_rf in old_files:
                old_rf.deleted_at = now
                old_rf.save(update_fields=["deleted_at"])

            rendered = RenderedFile(
                project=project,
                generation_job=job,
                file_type=RenderedFile.FileType.MP4,
                mime_type="video/mp4",
                file_size_bytes=len(mp4_bytes),
                duration_seconds=render_meta["duration_seconds"],
                sha256_checksum=checksum,
            )
            rendered.file.name = rel_video_path
            rendered.save()

            job.state = GenerationJob.State.COMPLETED
            job.progress_completed = job.progress_total
            job.progress_stage = (
                f"Video ready ({render_meta['duration_seconds']}s, {len(narrations)} slide(s))"
            )
            job.finished_at = now
            job.save(update_fields=["state", "progress_completed", "progress_stage", "finished_at"])

            project.status = Project.Status.COMPLETED
            project.save(update_fields=["status", "updated_at"])

        for old_rf in old_files:
            if old_rf.file and old_rf.file.name:
                try:
                    storage.delete_file(old_rf.file.name)
                except StorageDeleteError:
                    logger.warning("Could not delete superseded video file %s", old_rf.id)

        log_audit_event(
            user=user,
            project_id=project.id,
            action="FINAL_VIDEO_RENDERED",
            metadata={
                "request_id": req_id,
                "rendered_file_id": str(rendered.id),
                "draft_version": approved_version,
                "slide_count": len(narrations),
                "duration_seconds": render_meta["duration_seconds"],
                "file_size_bytes": len(mp4_bytes),
            },
        )
        return job

    except (TTSError, VideoRenderError) as exc:
        logger.warning("Final video render failed request_id=%s job_id=%s code=%s", req_id, job.id, exc.code)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Video rendering failed"
        job.error_code = exc.code
        job.error_message = exc.message[:500]
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.FAILED
        project.save(update_fields=["status", "updated_at"])
        return job
    except ValidationError as exc:
        logger.warning("Final video render blocked by validation request_id=%s job_id=%s", req_id, job.id)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Video rendering blocked"
        job.error_code = "VALIDATION_ERROR"
        job.error_message = str(exc.detail)[:500]
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.AWAITING_USER_REVIEW
        project.save(update_fields=["status", "updated_at"])
        return job
    except StorageError:
        logger.exception("Private storage failure during video render request_id=%s job_id=%s", req_id, job.id)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Video storage failed"
        job.error_code = "STORAGE_SAVE_FAILED"
        job.error_message = "Could not save the generated video to private storage."
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.FAILED
        project.save(update_fields=["status", "updated_at"])
        return job
    except Exception:
        logger.exception("Unexpected error during final video render request_id=%s job_id=%s", req_id, job.id)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Video rendering failed"
        job.error_code = "INTERNAL_ERROR"
        job.error_message = "An unexpected error occurred while rendering the narrated video. Please retry."
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.FAILED
        project.save(update_fields=["status", "updated_at"])
        return job


def get_project_download_payload(project: Project) -> dict | None:
    """Return the unified MP4 video deliverable metadata for a project."""
    rendered = (
        RenderedFile.objects.filter(
            project=project,
            file_type=RenderedFile.FileType.MP4,
            deleted_at__isnull=True,
        )
        .order_by("-created_at")
        .first()
    )
    if not rendered:
        return None

    slug = _safe_slug(project.title)
    filename = f"{slug}.mp4"
    return {
        "project_id": str(project.id),
        "requested_output_format": project.output_format,
        "delivered_format": "VIDEO",
        "expires_in_seconds": 3600,
        "is_mock": False,
        "primary_asset": {
            "id": str(rendered.id),
            "type": "MP4",
            "filename": filename,
            "mime_type": rendered.mime_type,
            "file_size_bytes": rendered.file_size_bytes,
            "size_label": _format_size_label(rendered.file_size_bytes),
            "duration_seconds": (
                float(rendered.duration_seconds) if rendered.duration_seconds is not None else None
            ),
            "url": f"/api/projects/{project.id}/files/{rendered.id}",
            "download_url": f"/api/projects/{project.id}/files/{rendered.id}?download=1",
        },
        "companion_assets": [],
    }
