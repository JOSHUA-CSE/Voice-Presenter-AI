# VoicePresenter AI — Phased Development Plan (MySQL 8 Prototype)

> **Master Reference:** `Docs/VoicePresenter_AI_Complete_Project_Specification.docx`  
> **Stage:** College-Level Working Prototype running locally with React (JavaScript) + Django DRF + **MySQL 8 (InnoDB)** + Private `media/` Storage.  
> **Core Rule:** Uploaded voice audio is exclusively a speaker reference for authorized ElevenLabs TTS conditioning. Never transcribe it, extract keywords/topics, or send it to Gemini or Tavily.

---

## Strict Development Rules

1. Build strictly phase-by-phase and wait for user approval before each subsequent phase.
2. No Docker, Docker Compose, Kubernetes, PostgreSQL, MongoDB, Firebase, Cloudflare R2, or AWS S3 during the prototype stage.
3. Keep all secrets (`DJANGO_SECRET_KEY`, `MYSQL_PASSWORD`, `GEMINI_API_KEY`, `TAVILY_API_KEY`, `ELEVENLABS_API_KEY`) strictly in backend `.env`, never in frontend `VITE_*` variables.
4. Keep `media/` private (never exposed as public static URLs) and strictly in `.gitignore`.
5. Update `Docs/DEVELOPMENT_LOG.md` after every phase.

---

## Phase 1 — Frontend UI & UX (Completed)

- **Stack:** React + **JavaScript (`.jsx`)** + Vite + Tailwind CSS + React Router + Axios + Lucide Icons.
- **Status:** Completed and verified (`oxlint` 0 warnings/errors, `vite build` clean). Currently uses isolated `mockApi.js` until Phase 2 real APIs are verified.

---

## Phase 2 — Django Backend Refactoring, Auth & MySQL 8 Foundation

- **Scope (Pending Approval):**
  - Refactor pre-pivot Django models to the approved 9-table structure (`User`, `Project`, `VoiceProfile`, `VoiceConsentRecord`, `Slide`, `Narration`, `GenerationJob`, `RenderedFile`, `ResearchSource`) + `AuditEvent`.
  - Configure MySQL 8 (InnoDB) via `mysqlclient` and `.env` credentials (`MYSQL_*`).
  - Verify auth (`register`, `login`, `logout`, `me`, profile update), project CRUD, ownership permissions (`404` on cross-user access), and tests against local MySQL 8.
  - Connect React frontend (`frontend/src/services/apiClient.js`) to real Auth + Project APIs and remove mock auth/project data once verified.
- **Dependencies:** Python 3.12, local MySQL 8 Server (`voicepresenter_ai` database created by user), `mysqlclient`.

---

## Phase 3 — Private `media/` Storage, Voice Upload & Consent

- **Scope:**
  - Implement modular `StorageBackend` (`backend/storage/backends.py`) managing `media/voice_references/<user_id>/<project_id>/`, `media/generated_audio/`, `media/presentations/`, `media/videos/`, `media/temporary/`.
  - Implement `VoiceConsentRecord` + `VoiceProfile` upload endpoint (`POST /api/projects/{id}/voice-reference`) with magic-byte + `ffprobe` validation, size/duration limits, and `DELETE /api/projects/{id}/voice-reference` cleanup.
  - Add static/runtime guard tests proving zero ASR/transcription libraries or calls exist.
- **Dependencies:** Local `FFmpeg` / `FFprobe`.

---

## Phase 4 — AI Content & Tavily Research Engine

- **Scope:**
  - Implement provider-independent research adapter + **Tavily** integration (`TAVILY_API_KEY`) storing `ResearchSource` rows.
  - Implement **Gemini API** structured-output adapter (`GEMINI_API_KEY`) + Pydantic validation persisting versioned `Slide` and `Narration` rows (`draft_version = 1`).
  - Verify via automated payload tests that neither Gemini nor Tavily ever receives uploaded audio or transcripts.

---

## Phase 5 — Script Review & Draft Versioning

- **Scope:**
  - Implement `GET /api/projects/{id}/draft`, `PATCH /api/projects/{id}/draft` (incrementing `draft_version` to preserve version history), and `POST /api/projects/{id}/approve-draft`.
  - Connect `ContentReviewPage.jsx` to real draft APIs.

---

## Phase 6 — Provider-Independent TTS Adapter & ElevenLabs Integration

- **Scope:**
  - Implement `TTSProviderAdapter` (`backend/voice/base.py`) + **ElevenLabs** adapter (`ELEVENLABS_API_KEY`).
  - Verify ElevenLabs API access, voice-cloning eligibility, pricing, language support, and consent compliance before integration.
  - Generate fixed neutral-sentence preview (`POST /api/projects/{id}/voice-preview`) and per-slide narration WAV/MP3 files under `media/generated_audio/<user_id>/<project_id>/`.
  - Enforce clean deletion of ElevenLabs temporary voice IDs and local voice files upon `DELETE`.

---

## Phase 7 — PPTX Generation (`python-pptx`)

- **Scope:** Generate editable `.pptx` (themes, layouts, speaker notes, references slide, embedded slide-level audio + companion audio ZIP) saved under `media/presentations/<user_id>/<project_id>/` and tracked in `RenderedFile`.

---

## Phase 8 — Video Generation (`Python + FFmpeg`)

- **Scope:** Generate 16:9 H.264/AAC `.mp4` synchronized to exact narration audio durations with script-aligned burned-in + `.srt` subtitles and thumbnail under `media/videos/<user_id>/<project_id>/`, tracked in `RenderedFile`.

---

## Phase 9 — Prototype Background Job Runner & Private File Downloads

- **Scope:**
  - Implement lightweight `ThreadPoolExecutor` job runner updating MySQL `GenerationJob` rows (keeping interface clean for optional Celery/Redis later).
  - Implement authenticated owner-checked `FileResponse` download endpoints (`GET /api/projects/{id}/download`, `GET /api/projects/{id}/files/{file_id}`).
  - Remove remaining Phase 1 mocks in React (`Progress`, `Results`, `VoicePreview`).

---

## Phase 10 — Prototype QA & Security Verification

- **Scope:** Execute full `pytest`, React lint/build, cross-user IDOR tests, upload attack tests, deletion cleanup verification, and end-to-end PPTX/MP4 checks against `Docs/TESTING_CHECKLIST.md`.
