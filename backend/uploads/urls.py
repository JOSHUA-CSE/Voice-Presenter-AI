from django.urls import path

from .views import (
    ProjectVoiceReferenceSelectView,
    ProjectVoiceReferenceView,
    VoiceProfileDetailView,
    VoiceProfileListView,
)

urlpatterns = [
    path("projects/<uuid:project_id>/voice-reference", ProjectVoiceReferenceView.as_view(), name="project-voice-reference"),
    path("projects/<uuid:project_id>/voice-reference/select", ProjectVoiceReferenceSelectView.as_view(), name="project-voice-reference-select"),
    path("voice-profiles", VoiceProfileListView.as_view(), name="voice-profile-list"),
    path("voice-profiles/<uuid:profile_id>", VoiceProfileDetailView.as_view(), name="voice-profile-detail"),
]

