from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from consent.services import CURRENT_CONSENT_TEXT_VERSION
from projects.models import Project
from .models import VoiceProfile
from .serializers import VoiceProfileSerializer
from .services import delete_voice_profile, select_existing_voice_profile, upload_voice_profile


class ProjectVoiceReferenceView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "voice_upload"

    def _get_owned_project(self, request, project_id) -> Project:
        return get_object_or_404(Project, id=project_id, user=request.user)

    def _get_active_profile(self, project: Project) -> VoiceProfile | None:
        return (
            project.voice_profiles.select_related("consent_record", "project")
            .filter(deleted_at__isnull=True)
            .order_by("-created_at")
            .first()
        )

    def get(self, request, project_id):
        project = self._get_owned_project(request, project_id)
        profile = self._get_active_profile(project)
        if not profile:
            return Response(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "No active voice profile exists for this project.",
                        "details": {},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(VoiceProfileSerializer(profile).data)

    def post(self, request, project_id):
        project = self._get_owned_project(request, project_id)
        profile = upload_voice_profile(
            user=request.user,
            project=project,
            uploaded_file=request.FILES.get("audio_file"),
            consent_confirmed=request.data.get("consent_confirmed", False),
            authorization_type=request.data.get("authorization_type", "self_owned"),
            consent_text_version=request.data.get("consent_text_version", CURRENT_CONSENT_TEXT_VERSION),
            reference_text=request.data.get("reference_text", ""),
            remote_addr=request.META.get("REMOTE_ADDR"),
        )
        return Response(VoiceProfileSerializer(profile).data, status=status.HTTP_201_CREATED)

    def delete(self, request, project_id):
        project = self._get_owned_project(request, project_id)
        profile = self._get_active_profile(project)
        if not profile:
            return Response(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "No active voice profile exists for this project.",
                        "details": {},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        delete_voice_profile(profile, user=request.user, reason="user_requested")
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjectVoiceReferenceSelectView(APIView):
    """Attach an existing owned, consented VoiceProfile to a project."""

    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        project = get_object_or_404(Project, id=project_id, user=request.user)
        payload = request.data or {}
        profile_id = payload.get("voice_profile_id")
        if not profile_id:
            return Response(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "voice_profile_id is required.",
                        "details": {"voice_profile_id": ["This field is required."]},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        profile = select_existing_voice_profile(
            user=request.user,
            project=project,
            source_profile_id=profile_id,
            consent_confirmed=payload.get("consent_confirmed", True),
            reference_text=payload.get("reference_text") if "reference_text" in payload else None,
            remote_addr=request.META.get("REMOTE_ADDR"),
        )
        return Response(VoiceProfileSerializer(profile).data, status=status.HTTP_200_OK)


class VoiceProfileListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = VoiceProfileSerializer

    def get_queryset(self):
        return (
            VoiceProfile.objects.select_related("consent_record", "project")
            .filter(user=self.request.user, deleted_at__isnull=True)
            .order_by("-created_at")
        )


class VoiceProfileDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, profile_id):
        profile = get_object_or_404(
            VoiceProfile.objects.select_related("consent_record", "project"),
            id=profile_id,
            user=request.user,
            deleted_at__isnull=True,
        )
        return Response(VoiceProfileSerializer(profile).data)

    def delete(self, request, profile_id):
        profile = get_object_or_404(
            VoiceProfile,
            id=profile_id,
            user=request.user,
            deleted_at__isnull=True,
        )
        delete_voice_profile(profile, user=request.user, reason="user_requested")
        return Response(status=status.HTTP_204_NO_CONTENT)

