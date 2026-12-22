import uuid

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from projects.models import Project
from rendering.services import (
    create_final_output_job,
    execute_final_output_job,
    get_project_download_payload,
)
from voice.huggingface_f5_service import TTSError

from .models import GenerationJob
from .runner import submit_background_task


class GenerationJobSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = GenerationJob
        fields = [
            "id",
            "project_id",
            "draft_version",
            "task_type",
            "state",
            "progress_stage",
            "progress_completed",
            "progress_total",
            "error_code",
            "error_message",
            "started_at",
            "finished_at",
            "created_at",
        ]


class JobDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, job_id):
        job = get_object_or_404(GenerationJob, id=job_id, project__user=request.user)
        return Response(GenerationJobSerializer(job).data)


class JobCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, job_id):
        job = get_object_or_404(GenerationJob, id=job_id, project__user=request.user)
        if job.state in {
            GenerationJob.State.COMPLETED,
            GenerationJob.State.AWAITING_USER_REVIEW,
            GenerationJob.State.FAILED,
            GenerationJob.State.CANCELLED,
        }:
            return Response(GenerationJobSerializer(job).data, status=status.HTTP_200_OK)

        job.state = GenerationJob.State.CANCELLED
        job.progress_stage = "Cancelled by user"
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "finished_at"])

        project = job.project
        project.status = project.Status.CANCELLED
        project.save(update_fields=["status", "updated_at"])
        return Response(GenerationJobSerializer(job).data, status=status.HTTP_200_OK)


class GenerateOutputGateView(APIView):
    """Queue unified narrated MP4 video rendering for both PPT and VIDEO project modes."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "voice_synthesis"

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        payload = request.data or {}
        idem_key = payload.get("idempotency_key")
        req_id = uuid.uuid4().hex[:12]

        try:
            job, should_run = create_final_output_job(
                user=request.user,
                project=project,
                idempotency_key=idem_key,
            )
        except TTSError as exc:
            return Response(
                {"error": {"code": exc.code, "message": exc.message, "details": {}}},
                status=exc.status_code,
            )

        if should_run:
            submit_background_task(execute_final_output_job, job.id, request_id=req_id)
            job.refresh_from_db()

        serialized = GenerationJobSerializer(job).data
        serialized["job_id"] = str(job.id)
        return Response(serialized, status=status.HTTP_202_ACCEPTED)


class LatestOutputJobView(APIView):
    """Retrieve the latest FINAL_OUTPUT job status for a project."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        job = (
            GenerationJob.objects.filter(
                project=project,
                task_type=GenerationJob.TaskType.FINAL_OUTPUT,
            )
            .order_by("-created_at")
            .first()
        )
        if not job:
            return Response({"job": None})
        return Response({"job": GenerationJobSerializer(job).data})


class ProjectDownloadListView(APIView):
    """Return authenticated download and playback URLs for the unified MP4 video."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        payload = get_project_download_payload(project)
        if not payload:
            return Response(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "No rendered MP4 video exists for this project yet.",
                        "details": {},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(payload)
