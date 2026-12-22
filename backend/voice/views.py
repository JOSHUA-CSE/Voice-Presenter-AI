import uuid

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from content.models import Narration
from jobs.models import GenerationJob
from jobs.runner import submit_background_task
from jobs.views import GenerationJobSerializer
from projects.models import Project
from storage.backends import get_storage_backend
from uploads.serializers import VoiceProfileSerializer
from .huggingface_f5_service import TTSError
from .services import (
    check_f5_tts_connection,
    create_narration_generation_job,
    delete_narration_audio,
    execute_narration_generation_job,
    get_active_voice_profile,
    list_project_narrations_payload,
    update_voice_profile_reference_text,
)


class F5TTSConnectionStatusView(APIView):
    """Authenticated backend health/contract probe against the Hugging Face F5-TTS Space."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id=None):
        if project_id is not None:
            get_object_or_404(Project, id=project_id, user=request.user)
        return Response(check_f5_tts_connection())


class ProjectVoiceProfileStatusView(APIView):
    """Retrieve and update metadata for a project's private uploaded voice profile."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        profile = get_active_voice_profile(project)
        if not profile:
            return Response(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "No active voice reference exists for this project.",
                        "details": {},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(VoiceProfileSerializer(profile).data)

    def patch(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        payload = request.data or {}
        profile = update_voice_profile_reference_text(
            user=request.user,
            project=project,
            reference_text=payload.get("reference_text", ""),
            voice_profile_id=payload.get("voice_profile_id") or None,
        )
        return Response(VoiceProfileSerializer(profile).data)


class NarrationGenerateView(APIView):
    """Start per-slide F5-TTS WAV narration generation strictly from approved scripts."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "voice_synthesis"

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        payload = request.data or {}
        slide_id = payload.get("slide_id") or None
        idem_key = payload.get("idempotency_key")
        voice_profile_id = payload.get("voice_profile_id") or None
        reference_text = payload["reference_text"] if "reference_text" in payload else None
        raw_seed = payload.get("seed")
        seed = None
        if raw_seed is not None and raw_seed != "":
            try:
                seed = int(raw_seed)
            except (TypeError, ValueError) as exc:
                raise ValidationError({"seed": "seed must be an integer."}) from exc

        req_id = uuid.uuid4().hex[:12]
        try:
            job, narration_ids, resolved_profile_id = create_narration_generation_job(
                user=request.user,
                project=project,
                slide_id=slide_id,
                idempotency_key=idem_key,
                voice_profile_id=voice_profile_id,
                reference_text=reference_text,
            )
        except TTSError as exc:
            return Response(
                {
                    "error": {
                        "code": exc.code,
                        "message": exc.message,
                        "details": {},
                    }
                },
                status=exc.status_code,
            )

        if narration_ids:
            submit_background_task(
                execute_narration_generation_job,
                job.id,
                narration_ids,
                seed=seed,
                voice_profile_id=resolved_profile_id,
                request_id=req_id,
            )
            job.refresh_from_db()

        serialized = GenerationJobSerializer(job).data
        serialized["job_id"] = str(job.id)
        return Response(serialized, status=status.HTTP_202_ACCEPTED)


class NarrationLatestJobView(APIView):
    """Retrieve the latest VOICE_NARRATION job status and per-slide progress for a project."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        job = (
            GenerationJob.objects.filter(
                project=project,
                task_type=GenerationJob.TaskType.VOICE_NARRATION,
            )
            .order_by("-created_at")
            .first()
        )
        if not job:
            return Response({"job": None})
        return Response({"job": GenerationJobSerializer(job).data})


class ProjectNarrationsListView(APIView):
    """List per-slide approved narration scripts and synthesized audio metadata."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        return Response(list_project_narrations_payload(project))


class NarrationAudioView(APIView):
    """Authenticated, owner-checked streaming, download, and deletion endpoint for generated WAV narration."""

    permission_classes = [IsAuthenticated]

    def get(self, request, narration_id):
        narration = get_object_or_404(
            Narration.objects.select_related("project", "slide"),
            id=narration_id,
            project__user=request.user,
        )
        if not narration.audio_relative_path:
            raise Http404("Generated audio file not found.")

        storage = get_storage_backend()
        try:
            handle = storage.open_file(narration.audio_relative_path)
        except FileNotFoundError as exc:
            raise Http404("Generated audio file is missing from private storage.") from exc

        content_type = narration.audio_mime_type or "audio/wav"
        ext = ".mp3" if "mpeg" in content_type else ".wav"
        filename = f"slide_{narration.slide.slide_order:02d}_{narration.slide.slide_key}{ext}"

        response = FileResponse(handle, content_type=content_type)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        if request.query_params.get("download") in {"1", "true", "yes"}:
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    def delete(self, request, narration_id):
        narration = get_object_or_404(
            Narration.objects.select_related("project", "slide"),
            id=narration_id,
            project__user=request.user,
        )
        delete_narration_audio(user=request.user, narration=narration)
        return Response(status=status.HTTP_204_NO_CONTENT)
