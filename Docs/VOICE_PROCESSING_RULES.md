# VoicePresenter AI — Voice Processing, Consent & Licensing Rules

> **NON-NEGOTIABLE INVARIANT:**  
> The uploaded voice recording is **exclusively** a speaker-identity reference for authorized voice-cloning TTS conditioning. It must **never** be used as a content source.

---

## 1. Strictly Prohibited Operations on Uploaded Audio

The backend (`uploads/`, `voice/`, `content/`, `jobs/`) must **never**:
1. Run Automatic Speech Recognition (ASR), Speech-to-Text (STT), or audio transcription on the reference file.
2. Perform keyword extraction, topic detection, intent classification, or summarization on what the speaker said in the reference recording.
3. Pass any transcript, caption, or semantic summary of the reference recording to Gemini or any content-generation LLM.
4. Train or fine-tune foundational models on user voice recordings without separate explicit consent and lawful basis.
5. Allow cloning of public figures, celebrities, colleagues, or third parties without documented authorization.

*(Note: Subtitle generation in Phase 8 aligns the **already-generated, user-approved narration script** to the **TTS-generated audio timestamps** — never the uploaded reference recording.)*

---

## 2. Permitted Voice Processing Flow

1. **Affirmative Consent Check:** Reject uploads unless `consent_confirmed=true`, `authorization_type` is `self_owned` or `documented_authorization`, and `consent_text_version` is recorded in `VoiceConsentRecord`.
2. **Upload Validation (`uploads/`):**
   - Inspect file signature (magic bytes) and decode via `ffprobe` locally. Never trust filename extensions.
   - Enforce `MAX_REFERENCE_AUDIO_MB` (default `25` MB) and `MAX_REFERENCE_AUDIO_SECONDS` (default `180` s; recommended user guidance `30–60` s clean single-speaker speech).
   - Reject corrupted files, multi-track video masquerading as audio, extreme clipping, or zero-audio files.
3. **Audio Pre-conditioning (`voice/audio_utils.py`):**
   - Allowed transformations only: decode, inspect loudness/clipping/SNR, conservative silence trimming, optional mild denoising, and resampling to the selected TTS provider's required format.
   - Store under random UUID keys inside private `media/voice_references/<user_id>/<project_id>/` (never using original filenames or public URLs).
4. **Speaker Conditioning Note:**
   - Do **not** build an external ECAPA-TDNN or unrelated speaker-recognition encoder assuming it is compatible with a TTS model. Use the chosen TTS provider's documented input contract directly.
5. **Neutral Voice Preview:**
   - Synthesize a short preview sample using a **fixed neutral sample sentence** (e.g., *"Hello, this is a preview of your voice-matched narration for VoicePresenter AI."*) — never text extracted from the reference audio.
   - Require user preview/approval before full presentation synthesis.
6. **Full Slide-Level Synthesis:**
   - Synthesize **only** from the locked, user-approved `PresentationDocument.slides[].narration_text`.
   - Split long narration at natural paragraph/sentence boundaries (never tiny phoneme-breaking chunks).
   - Keep provider voice settings consistent across all slides in a project.
   - Measure output duration, peak amplitude/clipping, unintended silence, and basic intelligibility; regenerate failed segments.

---

## 3. Model & Provider Licensing Policy

- **XTTS-v2 (Coqui Public Model License — CPML):**  
  - CPML restricts XTTS-v2 and its outputs to **non-commercial** purposes.
  - **Rule:** Do **not** deploy XTTS-v2 in production or assume open weights allow commercial usage. XTTS-v2 may only be referenced for permitted non-commercial prototype evaluation after reading `https://coqui.ai/cpml.txt`.
- **Initial Commercial Provider — ElevenLabs (`ELEVENLABS_API_KEY`):**  
  - Implement a provider-neutral `TTSProviderAdapter` (`backend/voice/base.py`) with an ElevenLabs adapter (`backend/voice/providers/elevenlabs.py`).
  - Before enabling live synthesis, verify ElevenLabs API tier access, Instant/Professional Voice Cloning eligibility, pricing/character quotas, English/target-language support, and explicit consent requirements.
  - Ensure uploaded audio is sent **only** to ElevenLabs for authorized voice conditioning—never to Gemini or Tavily—and clean up any created temporary ElevenLabs voice IDs on deletion.

---

## 4. Disclosure, Retention & Deletion

- **Honest Representation:** UI and metadata must describe output as *"voice-matched narration generated using your authorized voice reference"* — never promise "100% exact voice replication".
- **Retention TTL:** Raw reference audio and temporary conditioning data expire automatically after `VOICE_REFERENCE_RETENTION_HOURS` (default `24` hours) via a cleanup command/scheduled check.
- **User-Triggered Deletion:** `DELETE /api/projects/{id}/voice-reference` and `DELETE /api/projects/{id}` immediately delete raw audio, normalized audio, provider voice conditioning IDs/caches, and rendered local files, recording a redacted `AuditEvent`.
