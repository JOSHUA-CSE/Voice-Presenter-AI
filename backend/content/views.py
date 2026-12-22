import uuid

from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from jobs.models import GenerationJob
from jobs.runner import submit_background_task
from projects.models import Project
from projects.serializers import ProjectWriteSerializer
from .services import (
    add_slide_as_new_version,
    approve_active_draft,
    delete_project_draft_data,
    delete_slide_as_new_version,
    edit_slide_as_new_version,
    execute_content_generation_job,
    get_project_draft_payload,
    list_draft_versions,
    reorder_slides_as_new_version,
    request_draft_changes,
    restore_draft_version,
    submit_draft_for_review,
    update_project_draft_version,
)


class GenerateContentInputSerializer(serializers.Serializer):
    topic = serializers.CharField(required=False, allow_blank=True)
    audience = serializers.ChoiceField(choices=Project.Audience.choices, required=False)
    language = serializers.CharField(required=False)
    style = serializers.ChoiceField(choices=Project.Style.choices, required=False)
    target_duration_seconds = serializers.IntegerField(required=False, min_value=60, max_value=1800)
    requested_slide_count = serializers.IntegerField(required=False, allow_null=True, min_value=3, max_value=25)
    additional_instructions = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    idempotency_key = serializers.CharField(required=False, allow_blank=True, max_length=128)


class GenerateContentView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "content_gen"

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        serializer = GenerateContentInputSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        update_payload = {
            k: v
            for k, v in data.items()
            if k
            in {
                "topic",
                "audience",
                "language",
                "style",
                "target_duration_seconds",
                "requested_slide_count",
                "additional_instructions",
            }
        }
        if update_payload:
            write_ser = ProjectWriteSerializer(project, data=update_payload, partial=True)
            write_ser.is_valid(raise_exception=True)
            project = write_ser.save()

        cleaned_topic = (project.topic or "").strip()
        if len(cleaned_topic) < 5:
            raise serializers.ValidationError({"topic": "Presentation topic must be at least 5 characters."})

        idem_key = (data.get("idempotency_key") or "").strip() or None
        if idem_key:
            existing = GenerationJob.objects.filter(project=project, idempotency_key=idem_key).first()
            if existing:
                return Response(
                    {
                        "job_id": str(existing.id),
                        "project_id": str(project.id),
                        "state": existing.state,
                        "progress_stage": existing.progress_stage,
                    },
                    status=status.HTTP_202_ACCEPTED,
                )

        job = GenerationJob.objects.create(
            project=project,
            task_type=GenerationJob.TaskType.CONTENT_GENERATION,
            state=GenerationJob.State.QUEUED,
            progress_stage="Queued for research & presentation drafting",
            worker_task_id=uuid.uuid4().hex,
            idempotency_key=idem_key,
        )
        project.status = Project.Status.QUEUED
        project.save(update_fields=["status", "updated_at"])

        submit_background_task(execute_content_generation_job, job.id)
        job.refresh_from_db()

        return Response(
            {
                "job_id": str(job.id),
                "project_id": str(project.id),
                "state": job.state,
                "progress_stage": job.progress_stage,
            },
            status=status.HTTP_202_ACCEPTED,
        )


class ProjectDraftView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        version_param = request.query_params.get("version")
        version = int(version_param) if version_param and version_param.isdigit() else None
        payload = get_project_draft_payload(project, version=version)
        if payload is None:
            return Response(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "No generated presentation draft exists for this project yet.",
                        "details": {},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(payload)

    def patch(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        expected_version = request.data.get("expected_version")
        content_json = request.data.get("content_json")
        if not isinstance(content_json, dict):
            raise serializers.ValidationError({"content_json": "Valid content_json object is required."})
        updated = update_project_draft_version(
            project=project,
            expected_version=int(expected_version) if expected_version is not None else None,
            content_json=content_json,
        )
        return Response(updated)

    def delete(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        version_param = request.query_params.get("version")
        version = int(version_param) if version_param and version_param.isdigit() else None
        delete_project_draft_data(project, version=version)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjectSlidesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        version_param = request.query_params.get("version")
        version = int(version_param) if version_param and version_param.isdigit() else None
        payload = get_project_draft_payload(project, version=version)
        if payload is None:
            return Response(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "No slides have been generated for this project yet.",
                        "details": {},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {
                "project_id": str(project.id),
                "version": payload["version"],
                "approval_status": payload["approval_status"],
                "slides": payload["content_json"]["slides"],
                "sources": payload["content_json"]["sources"],
            }
        )

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        updated = add_slide_as_new_version(project=project, data=request.data or {})
        return Response(updated, status=status.HTTP_201_CREATED)


class ProjectSlideDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, project_id, slide_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        updated = edit_slide_as_new_version(project=project, slide_id=slide_id, updates=request.data or {})
        return Response(updated)

    def delete(self, request, project_id, slide_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        updated = delete_slide_as_new_version(project=project, slide_id=slide_id)
        return Response(updated)


class ProjectSlideNarrationView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, project_id, slide_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        if "narration_text" not in (request.data or {}):
            raise serializers.ValidationError({"narration_text": "narration_text is required."})
        updated = edit_slide_as_new_version(
            project=project,
            slide_id=slide_id,
            updates={"narration_text": request.data.get("narration_text")},
        )
        return Response(updated)


class ProjectSlideReorderView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        ordered_ids = (request.data or {}).get("ordered_slide_ids")
        if not isinstance(ordered_ids, list):
            raise serializers.ValidationError({"ordered_slide_ids": "A list of slide IDs is required."})
        updated = reorder_slides_as_new_version(project=project, ordered_slide_ids=ordered_ids)
        return Response(updated)


class DraftVersionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        return Response({"project_id": str(project.id), "versions": list_draft_versions(project)})


class DraftVersionRestoreView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id, version):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        updated = restore_draft_version(project=project, version=version)
        return Response(updated)


class SubmitReviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        updated = submit_draft_for_review(project)
        return Response(updated)


class ApproveDraftView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        version = (request.data or {}).get("version")
        updated = approve_active_draft(
            project,
            expected_version=int(version) if version is not None else None,
        )
        return Response(updated)


class RequestChangesView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        notes = (request.data or {}).get("review_notes", "")
        updated = request_draft_changes(project, review_notes=notes)
        return Response(updated)
