import json
import logging
import os
import subprocess
import uuid

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from audit.services import log_audit_event
from consent.services import require_valid_voice_consent
from content.models import Narration
from content.schemas import estimate_narration_seconds
from content.services import require_approved_presentation_draft
from jobs.models import GenerationJob
from projects.models import Project
from storage.backends import StorageDeleteError, StorageError, get_storage_backend
from uploads.models import VoiceProfile
from uploads.validators import _resolve_ffprobe
from .huggingface_f5_service import require_hf_f5_config
from .tts_adapter import TTSError, get_tts_adapter

logger = logging.getLogger(__name__)


class StorageDeleteConflict(APIException):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Could not delete the generated audio file from disk; database record was preserved."
    default_code = "STORAGE_DELETE_FAILED"


def get_active_voice_profile(project: Project) -> VoiceProfile | None:
    return (
        project.voice_profiles.select_related("consent_record", "project")
        .filter(deleted_at__isnull=True)
        .order_by("-created_at")
        .first()
    )


def check_f5_tts_connection() -> dict:
    """Inspect the Hugging Face ZeroGPU F5-TTS Space contract and reachability from Django."""
    return get_tts_adapter("f5_tts").get_connection_status_report()


def update_voice_profile_reference_text(
    *,
    user,
    project: Project,
    reference_text: str,
    voice_profile_id=None,
) -> VoiceProfile:
    """Store user-supplied transcript text matching the uploaded reference recording."""
    if voice_profile_id:
        profile = (
            VoiceProfile.objects.select_related("consent_record", "project")
            .filter(id=voice_profile_id, user=user, deleted_at__isnull=True)
            .first()
        )
        if not profile:
            raise Http404("Voice profile not found.")
        if not profile.consent_record or not profile.consent_record.consent_confirmed:
            raise ValidationError({"consent": "Selected voice profile requires active consent."})
    else:
        require_valid_voice_consent(project)
        profile = get_active_voice_profile(project)
        if not profile or profile.user_id != user.id:
            raise ValidationError(
                {"voice_profile": "An active uploaded voice recording owned by you is required."}
            )
    profile.reference_text = (reference_text or "").strip()[:2000]
    profile.save(update_fields=["reference_text"])
    return profile


def _measure_generated_audio_duration(abs_path, *, fallback_seconds: float) -> float:
    """Measure generated WAV duration via ffprobe when valid audio frames are present."""
    try:
        ffprobe_bin = _resolve_ffprobe()
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                str(abs_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            raw = json.loads(proc.stdout).get("format", {}).get("duration")
            if raw is not None:
                return round(max(0.5, float(raw)), 2)
    except Exception:
        pass
    return round(float(fallback_seconds), 2)


def _resolve_reference_audio_spec(profile: VoiceProfile) -> tuple[str, str, str]:
    """Return (storage_rel_path, filename, mime_type) for the user's exact voice reference."""
    if profile.normalized_relative_path:
        rel_path = profile.normalized_relative_path
        filename = os.path.basename(rel_path) or f"voice_{profile.id.hex[:8]}.wav"
        return rel_path, filename, "audio/wav"

    rel_path = profile.audio_file.name if profile.audio_file else ""
    filename = os.path.basename(rel_path) or f"voice_{profile.id.hex[:8]}.wav"
    mime_type = (profile.mime_type or "audio/wav").strip() or "audio/wav"
    return rel_path, filename, mime_type


def _require_ready_f5_voice_reference(
    project: Project,
    *,
    user,
    voice_profile_id=None,
    reference_text_override: str | None = None,
    check_storage: bool = True,
) -> tuple[VoiceProfile, str, str, str, str]:
    """Enforce explicit voice consent, user ownership, stored audio file, and matching reference_text."""
    if voice_profile_id:
        profile = (
            VoiceProfile.objects.select_related("consent_record", "project")
            .filter(id=voice_profile_id, user=user, deleted_at__isnull=True)
            .first()
        )
        if not profile:
            raise Http404("Selected voice profile was not found.")
        if not profile.consent_record or not profile.consent_record.consent_confirmed:
            raise ValidationError(
                {"consent": "A consented, active voice profile is required before voice synthesis."}
            )
    else:
        require_valid_voice_consent(project)
        profile = get_active_voice_profile(project)
        if not profile or profile.user_id != user.id:
            raise ValidationError(
                {"voice_profile": "An active uploaded voice recording owned by you is required."}
            )

    rel_path, filename, mime_type = _resolve_reference_audio_spec(profile)
    if not rel_path:
        raise ValidationError({"voice_profile": "Voice reference audio file path is missing."})

    if check_storage:
        storage = get_storage_backend()
        try:
            if not storage.exists(rel_path):
                raise ValidationError(
                    {"voice_profile": "Stored voice reference file is missing from private storage."}
                )
        except StorageError as exc:
            raise ValidationError(
                {"voice_profile": "Stored voice reference file could not be accessed in private storage."}
            ) from exc

    raw_ref_text = reference_text_override if reference_text_override is not None else profile.reference_text
    cleaned_ref_text = " ".join((raw_ref_text or "").split()).strip()
    if not cleaned_ref_text:
        raise ValidationError(
            {
                "reference_text": (
                    "A matching reference transcript for the selected voice recording is required before generating speech."
                )
            }
        )

    return profile, rel_path, filename, mime_type, cleaned_ref_text


def create_narration_generation_job(
    *,
    user,
    project: Project,
    slide_id=None,
    idempotency_key: str | None = None,
    voice_profile_id=None,
    reference_text: str | None = None,
) -> tuple[GenerationJob, list, object]:
    """Validate script approval, consent, voice reference, transcript, and F5-TTS config before queueing."""
    approved_version = require_approved_presentation_draft(project)
    profile, _rel_path, _filename, _mime, cleaned_ref_text = _require_ready_f5_voice_reference(
        project,
        user=user,
        voice_profile_id=voice_profile_id,
        reference_text_override=reference_text,
        check_storage=True,
    )
    if reference_text is not None and cleaned_ref_text != (profile.reference_text or "").strip():
        profile.reference_text = cleaned_ref_text[:2000]
        profile.save(update_fields=["reference_text"])

    require_hf_f5_config()

    cleaned_key = (idempotency_key or "").strip() or None
    if cleaned_key:
        existing = GenerationJob.objects.filter(project=project, idempotency_key=cleaned_key).first()
        if existing:
            return existing, [], profile.id

    narrations_qs = (
        Narration.objects.select_related("slide")
        .filter(project=project, slide__draft_version=approved_version, is_approved=True)
        .order_by("slide__slide_order")
    )
    if slide_id is not None:
        narrations_qs = narrations_qs.filter(slide_id=slide_id)

    narrations = list(narrations_qs)
    if not narrations:
        raise ValidationError({"slide": "No approved narration script found to synthesize."})

    for narration in narrations:
        if not " ".join((narration.narration_text or "").split()).strip():
            raise ValidationError(
                {"narration_text": f"Target narration text for slide {narration.slide.slide_order} cannot be empty."}
            )

    with transaction.atomic():
        job = GenerationJob.objects.create(
            project=project,
            draft_version=approved_version,
            task_type=GenerationJob.TaskType.VOICE_NARRATION,
            state=GenerationJob.State.QUEUED,
            progress_stage=f"Queued F5-TTS narration for {len(narrations)} slide(s)",
            progress_completed=0,
            progress_total=len(narrations),
            worker_task_id=uuid.uuid4().hex,
            idempotency_key=cleaned_key,
        )
        project.tts_provider = "f5_tts"
        project.tts_voice_mode = Project.TtsVoiceMode.F5_TTS
        project.status = Project.Status.GENERATING_VOICE
        project.save(update_fields=["tts_provider", "tts_voice_mode", "status", "updated_at"])

    return job, [n.id for n in narrations], profile.id


def execute_narration_generation_job(
    job_id,
    narration_ids: list | None = None,
    *,
    seed: int | None = None,
    voice_profile_id=None,
    request_id: str | None = None,
) -> GenerationJob:
    """Synthesize per-slide WAV narration audio from approved scripts via Hugging Face F5-TTS into private storage."""
    req_id = request_id or uuid.uuid4().hex[:12]
    job = GenerationJob.objects.select_related("project", "project__user").get(id=job_id)
    project = job.project
    user = project.user

    def _is_cancelled() -> bool:
        job.refresh_from_db(fields=["state"])
        return job.state == GenerationJob.State.CANCELLED

    job.started_at = timezone.now()
    job.state = GenerationJob.State.GENERATING_VOICE
    job.progress_stage = "Verifying script approval, consent, and F5-TTS connection"
    job.save(update_fields=["started_at", "state", "progress_stage"])

    try:
        approved_version = require_approved_presentation_draft(project)
        if job.draft_version and approved_version != job.draft_version:
            raise ValidationError(
                {"approval": "Presentation approval version changed before synthesis completed."}
            )

        profile, ref_rel_path, ref_filename, ref_mime, ref_text = _require_ready_f5_voice_reference(
            project,
            user=user,
            voice_profile_id=voice_profile_id,
            check_storage=True,
        )

        qs = (
            Narration.objects.select_related("slide")
            .filter(project=project, slide__draft_version=approved_version, is_approved=True)
            .order_by("slide__slide_order")
        )
        if narration_ids:
            qs = qs.filter(id__in=narration_ids)
        narrations = list(qs)
        if not narrations:
            raise ValidationError({"narration": "No approved slide narrations available for generation."})

        job.progress_total = len(narrations)
        job.progress_completed = 0
        job.save(update_fields=["progress_total", "progress_completed"])

        storage = get_storage_backend()
        tts = get_tts_adapter("f5_tts")

        for idx, narration in enumerate(narrations, start=1):
            if _is_cancelled():
                return job

            project.refresh_from_db()
            current_approved = require_approved_presentation_draft(project)
            if current_approved != approved_version:
                raise ValidationError({"approval": "Draft edits invalidated script approval during narration."})

            slide = narration.slide
            slide_req_id = f"{req_id}-s{slide.slide_order}"
            job.progress_stage = f"Synthesizing slide {idx}/{len(narrations)} via F5-TTS: {slide.title[:50]}"
            job.save(update_fields=["progress_stage"])

            narration.audio_status = Narration.AudioStatus.GENERATING
            narration.audio_error_code = None
            narration.audio_error_message = None
            narration.save(update_fields=["audio_status", "audio_error_code", "audio_error_message", "updated_at"])

            try:
                with storage.open_file(ref_rel_path) as ref_audio_file:
                    synth = tts.synthesize_speech(
                        text=narration.narration_text,
                        seed=seed,
                        reference_audio=ref_audio_file,
                        reference_text=ref_text,
                        filename=ref_filename,
                        content_type=ref_mime,
                        request_id=slide_req_id,
                    )
            except FileNotFoundError as exc:
                err = TTSError(
                    "MISSING_REFERENCE_AUDIO",
                    "Stored voice reference audio file could not be read from private storage.",
                    status_code=400,
                )
                narration.audio_status = Narration.AudioStatus.FAILED
                narration.audio_error_code = err.code
                narration.audio_error_message = err.message[:500]
                narration.save(
                    update_fields=["audio_status", "audio_error_code", "audio_error_message", "updated_at"]
                )
                raise err from exc
            except TTSError as exc:
                narration.audio_status = Narration.AudioStatus.FAILED
                narration.audio_error_code = exc.code
                narration.audio_error_message = exc.message[:500]
                narration.save(
                    update_fields=["audio_status", "audio_error_code", "audio_error_message", "updated_at"]
                )
                raise

            rel_path = (
                f"generated_audio/{user.id}/{project.id}/v{approved_version}/"
                f"{slide.slide_key}_{uuid.uuid4().hex[:12]}{synth.extension}"
            )
            try:
                abs_path = storage.save_bytes(rel_path, synth.audio_bytes)
            except StorageError as exc:
                err = TTSError(
                    "STORAGE_SAVE_FAILED",
                    "Could not save generated WAV audio to private storage.",
                    status_code=500,
                )
                narration.audio_status = Narration.AudioStatus.FAILED
                narration.audio_error_code = err.code
                narration.audio_error_message = err.message
                narration.save(
                    update_fields=["audio_status", "audio_error_code", "audio_error_message", "updated_at"]
                )
                raise err from exc
            old_path = narration.audio_relative_path

            est_fallback = float(
                narration.estimated_duration_seconds or estimate_narration_seconds(narration.narration_text)
            )
            actual_duration = _measure_generated_audio_duration(abs_path, fallback_seconds=est_fallback)

            narration.voice_profile = profile
            narration.audio_relative_path = rel_path
            narration.audio_mime_type = synth.mime_type
            narration.audio_file_size_bytes = len(synth.audio_bytes)
            narration.actual_audio_duration_seconds = actual_duration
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

            if old_path and old_path != rel_path:
                try:
                    storage.delete_file(old_path)
                except StorageDeleteError:
                    logger.warning(
                        "Could not remove previous audio file request_id=%s narration_id=%s",
                        req_id,
                        narration.id,
                    )

            job.progress_completed = idx
            job.save(update_fields=["progress_completed"])

        job.state = GenerationJob.State.COMPLETED
        job.progress_stage = f"Generated F5-TTS WAV narration for {len(narrations)} slide(s)"
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "finished_at"])

        project.status = Project.Status.AWAITING_USER_REVIEW
        project.save(update_fields=["status", "updated_at"])

        log_audit_event(
            user=user,
            project_id=project.id,
            action="NARRATION_AUDIO_GENERATED",
            metadata={
                "request_id": req_id,
                "draft_version": approved_version,
                "slide_count": len(narrations),
                "provider": "f5_tts",
                "voice_profile_id": str(profile.id),
            },
        )
        return job

    except TTSError as exc:
        logger.warning(
            "F5-TTS narration job failed cleanly request_id=%s job_id=%s code=%s",
            req_id,
            job.id,
            exc.code,
        )
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "F5-TTS voice narration failed"
        job.error_code = exc.code
        job.error_message = exc.message[:500]
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.FAILED
        project.save(update_fields=["status", "updated_at"])
        return job
    except (ValidationError, Http404) as exc:
        logger.warning("F5-TTS narration job blocked by validation request_id=%s job_id=%s", req_id, job.id)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Voice narration blocked"
        job.error_code = "VALIDATION_ERROR"
        job.error_message = str(getattr(exc, "detail", exc))[:500]
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.AWAITING_USER_REVIEW
        project.save(update_fields=["status", "updated_at"])
        return job
    except Exception:
        logger.exception("Unexpected failure in F5-TTS narration job request_id=%s job_id=%s", req_id, job.id)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Voice narration failed"
        job.error_code = "INTERNAL_ERROR"
        job.error_message = "An unexpected error occurred during F5-TTS voice synthesis. Please retry."
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.FAILED
        project.save(update_fields=["status", "updated_at"])
        return job


def list_project_narrations_payload(project: Project) -> dict:
    target_version = project.approved_version or project.active_draft_version
    narrations = list(
        Narration.objects.select_related("slide", "voice_profile")
        .filter(project=project, slide__draft_version=target_version)
        .order_by("slide__slide_order")
    )
    items = []
    ready_count = 0
    for n in narrations:
        has_audio = bool(n.audio_relative_path and n.audio_status == Narration.AudioStatus.READY)
        if has_audio:
            ready_count += 1
        items.append(
            {
                "id": str(n.id),
                "slide_id": str(n.slide_id),
                "slide_order": n.slide.slide_order,
                "slide_key": n.slide.slide_key,
                "slide_title": n.slide.title,
                "narration_text": n.narration_text,
                "is_approved": n.is_approved,
                "estimated_duration_seconds": float(n.estimated_duration_seconds),
                "actual_audio_duration_seconds": (
                    float(n.actual_audio_duration_seconds)
                    if n.actual_audio_duration_seconds is not None
                    else None
                ),
                "audio_status": n.audio_status,
                "audio_mime_type": n.audio_mime_type,
                "audio_file_size_bytes": n.audio_file_size_bytes,
                "audio_error_code": n.audio_error_code,
                "audio_error_message": n.audio_error_message,
                "audio_generated_at": n.audio_generated_at.isoformat() if n.audio_generated_at else None,
                "audio_voice_source": n.audio_voice_source,
                "audio_voice_label": n.audio_voice_label,
                "has_audio": has_audio,
                "audio_url": f"/api/narrations/{n.id}/audio" if has_audio else None,
                "download_url": f"/api/narrations/{n.id}/audio?download=1" if has_audio else None,
            }
        )

    is_script_approved = bool(
        project.approval_status == Project.ApprovalStatus.APPROVED
        and project.approved_version is not None
        and project.approved_version == project.active_draft_version
        and project.draft_approved_at is not None
    )
    return {
        "project_id": str(project.id),
        "version": target_version,
        "approval_status": project.approval_status,
        "is_script_approved": is_script_approved,
        "total_slides": len(items),
        "ready_count": ready_count,
        "tts_provider": "f5_tts",
        "tts_voice_mode": Project.TtsVoiceMode.F5_TTS,
        "narrations": items,
    }


def delete_narration_audio(*, user, narration: Narration) -> Narration:
    """Delete local synthesized narration audio first, then reset narration audio metadata."""
    storage = get_storage_backend()
    if narration.audio_relative_path:
        try:
            storage.delete_file(narration.audio_relative_path)
        except StorageDeleteError as exc:
            logger.error("Failed to delete narration audio file for %s", narration.id)
            raise StorageDeleteConflict() from exc

    narration.audio_relative_path = None
    narration.audio_mime_type = None
    narration.audio_file_size_bytes = None
    narration.actual_audio_duration_seconds = None
    narration.audio_status = Narration.AudioStatus.PENDING
    narration.audio_error_code = None
    narration.audio_error_message = None
    narration.audio_generated_at = None
    narration.audio_voice_source = ""
    narration.audio_voice_label = ""
    narration.save(
        update_fields=[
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

    log_audit_event(
        user=user,
        project_id=narration.project_id,
        action="NARRATION_AUDIO_DELETED",
        metadata={"narration_id": str(narration.id), "slide_id": str(narration.slide_id)},
    )
    return narration
