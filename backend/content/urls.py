from django.urls import path

from .views import (
    ApproveDraftView,
    DraftVersionListView,
    DraftVersionRestoreView,
    GenerateContentView,
    ProjectDraftView,
    ProjectSlideDetailView,
    ProjectSlideNarrationView,
    ProjectSlideReorderView,
    ProjectSlidesView,
    RequestChangesView,
    SubmitReviewView,
)

urlpatterns = [
    path("projects/<uuid:project_id>/generate-content", GenerateContentView.as_view(), name="project-generate-content"),
    path("projects/<uuid:project_id>/regenerate-content", GenerateContentView.as_view(), name="project-regenerate-content"),
    path("projects/<uuid:project_id>/draft", ProjectDraftView.as_view(), name="project-draft"),
    path("projects/<uuid:project_id>/draft/versions", DraftVersionListView.as_view(), name="project-draft-versions"),
    path("projects/<uuid:project_id>/draft/versions/<int:version>/restore", DraftVersionRestoreView.as_view(), name="project-draft-restore"),
    path("projects/<uuid:project_id>/draft/submit-review", SubmitReviewView.as_view(), name="project-draft-submit-review"),
    path("projects/<uuid:project_id>/approve-draft", ApproveDraftView.as_view(), name="project-approve-draft"),
    path("projects/<uuid:project_id>/draft/request-changes", RequestChangesView.as_view(), name="project-draft-request-changes"),
    path("projects/<uuid:project_id>/slides", ProjectSlidesView.as_view(), name="project-slides"),
    path("projects/<uuid:project_id>/slides/reorder", ProjectSlideReorderView.as_view(), name="project-slides-reorder"),
    path("projects/<uuid:project_id>/slides/<uuid:slide_id>", ProjectSlideDetailView.as_view(), name="project-slide-detail"),
    path("projects/<uuid:project_id>/slides/<uuid:slide_id>/narration", ProjectSlideNarrationView.as_view(), name="project-slide-narration"),
]
