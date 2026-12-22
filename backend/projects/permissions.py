from rest_framework.permissions import BasePermission


class IsProjectOwner(BasePermission):
    """Ensure every project or project-scoped object belongs to request.user."""

    def has_object_permission(self, request, view, obj) -> bool:
        if hasattr(obj, "user_id"):
            return obj.user_id == request.user.id
        if hasattr(obj, "project") and hasattr(obj.project, "user_id"):
            return obj.project.user_id == request.user.id
        return False
