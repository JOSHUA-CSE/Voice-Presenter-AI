from .huggingface_f5_service import (
    HuggingFaceF5Error,
    SynthesizedAudioResult,
    TTSError,
    check_connection as _check_hf_f5_connection,
    generate_audio as _generate_hf_f5_audio,
    read_hf_f5_config,
    require_hf_f5_config,
)

__all__ = [
    "F5TTSAdapter",
    "HuggingFaceF5Error",
    "SynthesizedAudioResult",
    "TTSError",
    "get_tts_adapter",
]


class F5TTSAdapter:
    """Backend-only adapter for the Hugging Face ZeroGPU F5-TTS Gradio Space."""

    provider_name = "f5_tts"

    def _require_ready_config(self) -> dict:
        return require_hf_f5_config()

    def check_connection(self, *, request_id: str | None = None) -> dict:
        return _check_hf_f5_connection(request_id=request_id)

    def get_connection_status_report(self, *, request_id: str | None = None) -> dict:
        """Return non-raising connection status payload for API and Voice Studio diagnostics."""
        cfg = read_hf_f5_config()
        base_report = {
            "provider": self.provider_name,
            "backend": "huggingface_zerogpu",
            "space_id": cfg["space_id"],
            "is_public_space": not cfg["token_configured"],
            "enabled": cfg["enabled"],
            "synthesis_enabled": cfg["synthesis_enabled"],
            "configured": cfg["space_configured"],
            "token_configured": cfg["token_configured"],
            "connected": False,
            "timeout_seconds": cfg["timeout_seconds"],
            "max_concurrency": cfg["max_concurrency"],
            "contract": None,
        }
        try:
            return self.check_connection(request_id=request_id)
        except TTSError as exc:
            base_report.update(
                {
                    "status": (
                        "DISABLED"
                        if exc.code in {"VOICE_SYNTHESIS_DISABLED", "HF_F5_DISABLED"}
                        else "UNCONFIGURED"
                        if exc.code == "TTS_NOT_CONFIGURED"
                        else "UNREACHABLE"
                    ),
                    "error_code": exc.code,
                    "message": exc.message,
                }
            )
            return base_report

    def synthesize_speech(
        self,
        *,
        text: str,
        reference_audio=None,
        reference_text: str = "",
        filename: str | None = None,
        content_type: str | None = None,
        request_id: str | None = None,
        reference_audio_bytes: bytes | None = None,
        seed: int | None = None,
    ) -> SynthesizedAudioResult:
        """Generate WAV audio via Hugging Face ZeroGPU Space /generate."""
        _ = seed
        audio_input = reference_audio if reference_audio is not None else reference_audio_bytes
        audio_bytes = _generate_hf_f5_audio(
            reference_audio=audio_input,
            reference_text=reference_text,
            target_text=text,
            filename=filename,
            content_type=content_type,
            request_id=request_id,
        )
        return SynthesizedAudioResult(
            audio_bytes=audio_bytes,
            mime_type="audio/wav",
            extension=".wav",
        )


def get_tts_adapter(provider_name: str | None = None) -> F5TTSAdapter:
    """Return the sole configured Hugging Face ZeroGPU F5-TTS backend adapter (no fallback engines)."""
    normalized = (provider_name or "f5_tts").strip().lower()
    if normalized in {"", "f5_tts", "f5", "f5-tts", "huggingface_f5"}:
        return F5TTSAdapter()
    raise TTSError(
        "TTS_PROVIDER_UNSUPPORTED",
        f"Provider '{provider_name}' is not supported. Only Hugging Face F5-TTS ('f5_tts') is enabled.",
        status_code=400,
    )
