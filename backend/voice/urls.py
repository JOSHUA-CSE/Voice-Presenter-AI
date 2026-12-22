from django.urls import path

from .views import (
    F5TTSConnectionStatusView,
    NarrationAudioView,
    NarrationGenerateView,
    NarrationLatestJobView,
    ProjectNarrationsListView,
    ProjectVoiceProfileStatusView,
)

urlpatterns = [
    path(
        "f5-tts/status",
        F5TTSConnectionStatusView.as_view(),
        name="f5-tts-status",
    ),
    path(
        "projects/<uuid:project_id>/f5-tts/status",
        F5TTSConnectionStatusView.as_view(),
        name="project-f5-tts-status",
    ),
    path(
        "projects/<uuid:project_id>/voice-profile",
        ProjectVoiceProfileStatusView.as_view(),
        name="project-voice-profile-status",
    ),
    path(
        "projects/<uuid:project_id>/narration/generate",
        NarrationGenerateView.as_view(),
        name="project-narration-generate",
    ),
    path(
        "projects/<uuid:project_id>/narration/jobs/latest",
        NarrationLatestJobView.as_view(),
        name="project-narration-latest-job",
    ),
    path(
        "projects/<uuid:project_id>/narrations",
        ProjectNarrationsListView.as_view(),
        name="project-narrations-list",
    ),
    path(
        "narrations/<uuid:narration_id>/audio",
        NarrationAudioView.as_view(),
        name="narration-audio",
    ),
]
