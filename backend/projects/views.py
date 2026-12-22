from django.db import transaction
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from audit.services import log_audit_event
from uploads.services import delete_project_media_files
from .models import Project
from .permissions import IsProjectOwner
from .serializers import ProjectSerializer, ProjectWriteSerializer


class ProjectListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Project.objects.filter(user=self.request.user).order_by("-updated_at")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ProjectWriteSerializer
        return ProjectSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = serializer.save(user=request.user)
        log_audit_event(
            user=request.user,
            project_id=project.id,
            action="PROJECT_CREATED",
            metadata={"output_format": project.output_format, "language": project.language},
        )
        return Response(ProjectSerializer(project).data, status=status.HTTP_201_CREATED)


class ProjectDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsProjectOwner]
    lookup_field = "pk"

    def get_queryset(self):
        # Filtering by request.user prevents resource enumeration (returns 404 for others' projects)
        return Project.objects.filter(user=self.request.user)

    def get_serializer_class(self):
        if self.request.method in {"PUT", "PATCH"}:
            return ProjectWriteSerializer
        return ProjectSerializer

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        project = serializer.save()
        log_audit_event(
            user=request.user,
            project_id=project.id,
            action="PROJECT_UPDATED",
            metadata={"fields": sorted(serializer.validated_data.keys())},
        )
        return Response(ProjectSerializer(project).data)

    @transaction.atomic
    def perform_destroy(self, instance: Project):
        project_id = instance.id
        delete_project_media_files(instance)
        instance.delete()
        log_audit_event(
            user=self.request.user,
            project_id=project_id,
            action="PROJECT_DELETED",
            metadata={"reason": "user_requested"},
        )
