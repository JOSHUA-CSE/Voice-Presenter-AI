from rest_framework import serializers

from .models import VoiceProfile


class VoiceProfileSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)
    project_title = serializers.CharField(source="project.title", read_only=True)
    duration_seconds = serializers.FloatField(read_only=True)
    consent = serializers.SerializerMethodField()
    audio_url = serializers.SerializerMethodField()

    class Meta:
        model = VoiceProfile
        fields = [
            "id",
            "project_id",
            "project_title",
            "mime_type",
            "file_size_bytes",
            "duration_seconds",
            "reference_text",
            "expires_at",
            "created_at",
            "consent",
            "audio_url",
        ]

    def get_consent(self, obj: VoiceProfile) -> dict:
        rec = obj.consent_record
        return {
            "id": str(rec.id),
            "consent_confirmed": rec.consent_confirmed,
            "authorization_type": rec.authorization_type,
            "consent_text_version": rec.consent_text_version,
            "confirmed_at": rec.confirmed_at.isoformat(),
        }

    def get_audio_url(self, obj: VoiceProfile) -> str:
        return f"/api/voice-profiles/{obj.id}/audio"
