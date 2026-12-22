from django.contrib import admin
from django.db import connection
from django.urls import include, path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])
def health_view(_request):
    """Liveness and database connectivity check."""
    db_status = "ok"
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1;")
    except Exception:
        db_status = "error"
    return Response({"status": "ok" if db_status == "ok" else "degraded", "db": db_status})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_view, name="api-health"),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("projects.urls")),
    path("api/", include("uploads.urls")),
    path("api/", include("voice.urls")),
    path("api/", include("storage.urls")),
    path("api/", include("content.urls")),
    path("api/", include("jobs.urls")),
]
