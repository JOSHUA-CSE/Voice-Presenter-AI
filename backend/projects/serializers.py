from rest_framework import serializers

from .models import Project

SUPPORTED_LANGUAGES = {"en"}


class ProjectSerializer(serializers.ModelSerializer):
    has_voice_reference = serializers.SerializerMethodField()
    voice_reference = serializers.SerializerMethodField()
    has_generated_draft = serializers.SerializerMethodField()
    has_ready_narration = serializers.SerializerMethodField()
    has_rendered_video = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id",
            "title",
            "topic",
            "language",
            "audience",
            "style",
            "target_duration_seconds",
            "requested_slide_count",
            "additional_instructions",
            "output_format",
            "theme",
            "status",
            "approval_status",
            "active_draft_version",
            "approved_version",
            "draft_approved_at",
            "review_notes",
            "learning_objectives_json",
            "tts_provider",
            "tts_voice_mode",
            "has_voice_reference",
            "voice_reference",
            "has_generated_draft",
            "has_ready_narration",
            "has_rendered_video",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "approval_status",
            "active_draft_version",
            "approved_version",
            "draft_approved_at",
            "review_notes",
            "learning_objectives_json",
            "tts_provider",
            "tts_voice_mode",
            "has_voice_reference",
            "voice_reference",
            "has_generated_draft",
            "has_ready_narration",
            "has_rendered_video",
            "created_at",
            "updated_at",
        ]

    def get_has_voice_reference(self, obj: Project) -> bool:
        return obj.voice_profiles.filter(deleted_at__isnull=True).exists()

    def get_has_generated_draft(self, obj: Project) -> bool:
        return obj.slides.filter(draft_version=obj.active_draft_version).exists()

    def get_has_ready_narration(self, obj: Project) -> bool:
        target_version = obj.approved_version or obj.active_draft_version
        qs = obj.narrations.filter(slide__draft_version=target_version, is_approved=True)
        if not qs.exists():
            return False
        return not qs.exclude(audio_status="READY").exists()

    def get_has_rendered_video(self, obj: Project) -> bool:
        return obj.rendered_files.filter(file_type="MP4", deleted_at__isnull=True).exists()

    def get_voice_reference(self, obj: Project):
        ref = (
            obj.voice_profiles.select_related("consent_record")
            .filter(deleted_at__isnull=True)
            .order_by("-created_at")
            .first()
        )
        if not ref:
            return None
        return {
            "id": str(ref.id),
            "mime_type": ref.mime_type,
            "duration_seconds": float(ref.duration_seconds),
            "file_size_bytes": ref.file_size_bytes,
            "reference_text": ref.reference_text,
            "expires_at": ref.expires_at.isoformat(),
            "audio_url": f"/api/voice-profiles/{ref.id}/audio",
            "consent": {
                "consent_confirmed": ref.consent_record.consent_confirmed,
                "authorization_type": ref.consent_record.authorization_type,
                "consent_text_version": ref.consent_record.consent_text_version,
                "confirmed_at": ref.consent_record.confirmed_at.isoformat(),
            },
        }


class ProjectWriteSerializer(serializers.ModelSerializer):
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)
    requested_slide_count = serializers.IntegerField(required=False, allow_null=True)
    additional_instructions = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    class Meta:
        model = Project
        fields = [
            "title",
            "topic",
            "language",
            "audience",
            "style",
            "target_duration_seconds",
            "requested_slide_count",
            "additional_instructions",
            "output_format",
            "theme",
        ]

    def validate_topic(self, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise serializers.ValidationError("Topic must be at least 5 characters.")
        if len(cleaned) > 500:
            raise serializers.ValidationError("Topic cannot exceed 500 characters.")
        return cleaned

    def validate_language(self, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in SUPPORTED_LANGUAGES:
            raise serializers.ValidationError("Only English ('en') is supported in the current MVP release.")
        return cleaned

    def validate_target_duration_seconds(self, value: int) -> int:
        if value < 60 or value > 1800:
            raise serializers.ValidationError("Duration must be between 60 and 1800 seconds.")
        return value

    def validate_requested_slide_count(self, value: int | None) -> int | None:
        if value is not None and (value < 3 or value > 25):
            raise serializers.ValidationError("Slide count must be between 3 and 25 slides.")
        return value

    def validate(self, attrs):
        if not self.instance:
            topic = attrs.get("topic", "")
            title = attrs.get("title", "").strip()
            attrs["title"] = title if title else topic[:80]
        elif "title" in attrs:
            cleaned_title = attrs["title"].strip()
            if not cleaned_title:
                topic = attrs.get("topic", self.instance.topic)
                attrs["title"] = topic[:80]
            else:
                attrs["title"] = cleaned_title
        return attrs
