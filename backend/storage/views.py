import re

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from uploads.models import VoiceProfile
from .backends import get_storage_backend
from .models import RenderedFile


def _slug_filename(title: str, file_type: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-") or "presentation"
    ext = ".mp4" if file_type == RenderedFile.FileType.MP4 else ".bin"
    return f"{slug}{ext}"


class VoiceProfileAudioStreamView(APIView):
    """Authenticated, owner-checked audio streaming endpoint for private voice references."""

    permission_classes = [IsAuthenticated]

    def get(self, request, profile_id):
        profile = get_object_or_404(
            VoiceProfile,
            id=profile_id,
            user=request.user,
            deleted_at__isnull=True,
        )
        if not profile.audio_file:
            raise Http404("Audio file not found.")

        storage = get_storage_backend()
        stream_path = profile.normalized_relative_path or profile.audio_file.name
        stream_mime = "audio/wav" if profile.normalized_relative_path else profile.mime_type
        try:
            handle = storage.open_file(stream_path)
        except FileNotFoundError as exc:
            raise Http404("Audio file missing from private storage.") from exc

        response = FileResponse(handle, content_type=stream_mime)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class ProjectRenderedFileStreamView(APIView):
    """Authenticated, owner-checked streaming and download endpoint for final rendered MP4 videos."""

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id, file_id):
        rendered = get_object_or_404(
            RenderedFile.objects.select_related("project"),
            id=file_id,
            project_id=project_id,
            project__user=request.user,
            deleted_at__isnull=True,
        )
        if not rendered.file or not rendered.file.name:
            raise Http404("Rendered file not found.")

        storage = get_storage_backend()
        try:
            handle = storage.open_file(rendered.file.name)
        except FileNotFoundError as exc:
            raise Http404("Rendered file is missing from private storage.") from exc

        filename = _slug_filename(rendered.project.title, rendered.file_type)
        response = FileResponse(handle, content_type=rendered.mime_type or "video/mp4")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        if request.query_params.get("download") in {"1", "true", "yes"}:
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
