from django.urls import path

from .views import ProjectRenderedFileStreamView, VoiceProfileAudioStreamView

urlpatterns = [
    path(
        "voice-profiles/<uuid:profile_id>/audio",
        VoiceProfileAudioStreamView.as_view(),
        name="voice-profile-audio-stream",
    ),
    path(
        "projects/<uuid:project_id>/files/<uuid:file_id>",
        ProjectRenderedFileStreamView.as_view(),
        name="project-rendered-file-stream",
    ),
]
