from django.urls import path

from .views import (
    GenerateOutputGateView,
    JobCancelView,
    JobDetailView,
    LatestOutputJobView,
    ProjectDownloadListView,
)

urlpatterns = [
    path("jobs/<uuid:job_id>", JobDetailView.as_view(), name="job-detail"),
    path("jobs/<uuid:job_id>/cancel", JobCancelView.as_view(), name="job-cancel"),
    path("projects/<uuid:project_id>/generate-output", GenerateOutputGateView.as_view(), name="project-generate-output"),
    path("projects/<uuid:project_id>/output/latest", LatestOutputJobView.as_view(), name="project-output-latest"),
    path("projects/<uuid:project_id>/download", ProjectDownloadListView.as_view(), name="project-download"),
]
