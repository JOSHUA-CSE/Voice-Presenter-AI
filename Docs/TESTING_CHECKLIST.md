# VoicePresenter AI — Master Testing & Acceptance Checklist

> Reference: Specification Section 17 (`Testing and acceptance criteria`). Mark items `[x]` only after running verification tests in the corresponding phase.

---

## 1. Critical Specification Tests (Spec Section 17.1)

- [ ] **CT-01 Voice Upload & No-Transcription Guard:** Upload valid reference voice file -> validated via magic bytes & `ffprobe`, stored privately under `media/voice_references/<user_id>/<project_id>/` with random UUID key; zero ASR/transcription libraries or calls exist in code paths.
- [ ] **CT-02 Content LLM & Search Payload Isolation:** Inspect outbound Gemini & Tavily API requests -> contain only topic, settings, and retrieved research sources; zero audio files, conditioning data, or transcripts.
- [ ] **CT-03 Structured Content Draft:** Generate draft -> valid `PresentationDocument` JSON returned, passes Pydantic validation, `Slide`/`Narration`/`ResearchSource` rows saved in MySQL 8.
- [ ] **CT-04 Script Edit & Versioning:** Edit slide bullets/narration via `PATCH /api/projects/{id}/draft` -> `draft_version` increments in MySQL; unapproved draft cannot trigger TTS; approved `Narration` rows are used for TTS.
- [ ] **CT-05 Voice Preview:** Generate preview with fixed neutral sentence -> playable audio matches authorized speaker sufficiently for user approval.
- [ ] **CT-06 PPTX Export & Compatibility:** Re-open `.pptx` with `python-pptx` (slides, notes, media parts verified) AND manually verify slide-level audio playback in Microsoft PowerPoint Desktop + fallback audio bundle.
- [ ] **CT-07 MP4 Video Export & Sync:** Validate `.mp4` with `ffprobe` (16:9, H.264, AAC, 30 fps, exact audio-driven duration) and play in browser to confirm visual/audio/subtitle alignment.
- [ ] **CT-08 Cross-User Isolation (IDOR):** User A cannot read, edit, preview, cancel, download, or delete User B's projects, drafts, voice profiles, jobs, or local private files.
- [ ] **CT-09 Privacy & Voice Data Deletion:** Trigger `DELETE /api/projects/{id}/voice-reference`, `DELETE /api/projects/{id}`, and TTL purge -> raw reference, normalized audio, and provider conditioning cache deleted from disk & provider; `AuditEvent` recorded.
- [ ] **CT-10 Provider Failure & Idempotency:** Simulate LLM/Search/TTS/FFmpeg failure -> job transitions to `FAILED` with safe error code/message; retry is idempotent without duplicate billing or duplicate assets.

---

## 2. Security & Input Validation Tests (Phase 3 & 10)

- [ ] Reject missing/false `consent_confirmed` on voice upload (`400 Bad Request`).
- [ ] Reject spoofed audio file (e.g., `.exe` or `.txt` renamed to `.wav`) via magic bytes + `ffprobe`.
- [ ] Reject oversized (`> MAX_REFERENCE_AUDIO_MB`) and over-duration (`> MAX_REFERENCE_AUDIO_SECONDS`) audio files.
- [ ] Reject empty or overly long `topic` (`400 Bad Request`).
- [ ] Verify local private storage blocks unauthenticated file access (only owner-checked Django `FileResponse` streams files).
- [ ] Verify no API keys or secrets appear in frontend bundle (`dist/`) or logs.
- [ ] Verify logs redact raw audio bytes, tokens, and sensitive narration text.

---

## 3. MVP Definition of Done (Spec Section 17.2)

- [ ] User can register, log in, and create a project.
- [ ] User can enter a topic and choose PPTX or MP4 output.
- [ ] User can upload an authorized voice reference and confirm consent.
- [ ] Zero reference-audio transcription exists in code or provider payloads.
- [ ] Content is generated from topic + verified research and editable before synthesis.
- [ ] Voice-matched narration is generated from approved script using licensed TTS provider.
- [ ] PPTX or MP4 is generated, validated, previewable, and securely downloadable.
- [ ] Progress states, cancellations, and actionable errors work end-to-end.
- [ ] Privacy deletion and cross-user access tests pass.
- [ ] Commercial TTS licensing and cost estimates documented before public deployment.
