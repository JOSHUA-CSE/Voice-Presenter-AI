# VoicePresenter AI — Development Log

> Maintain this log after every completed phase with changed files, verification results, known issues, and next steps.

---

## Phase 0 — Repository Analysis & Development Documentation
- **Date:** 2026-11-26
- **Status:** Completed

---

## Phase 1 — Frontend UI and User Experience (Mock Data Only)
- **Date:** 2026-11-26
- **Status:** Completed — Awaiting User Approval to Begin Phase 2
- **Summary of Work Completed:**
  - Scaffolded React + JavaScript + Vite + Tailwind CSS v4 frontend in `frontend/` with React Router (`react-router-dom`), Axios (`axios`), and Lucide icons (`lucide-react`).
  - Implemented all 13 requested pages:
    1. Landing page (`/`)
    2. Registration page (`/register`)
    3. Login page (`/login`)
    4. User dashboard (`/dashboard`)
    5. New project creation page (`/projects/new`)
    6. Topic configuration page (`/projects/:projectId/topic`)
    7. Voice recording upload page (`/projects/:projectId/voice-upload`)
    8. Output format selection page (`/projects/:projectId/output-format`)
    9. Content review page (`/projects/:projectId/content-review`)
    10. Voice preview page (`/projects/:projectId/voice-preview`)
    11. Generation progress page (`/projects/:projectId/progress`)
    12. Final result and download page (`/projects/:projectId/result`)
    13. User settings page (`/settings`)
  - Implemented responsive desktop sidebar + mobile drawer (`AppShell`), Light/Dark theme persistence (`ThemeContext`), accessible form validation, loading/error/empty states (`States.jsx`), and clear separation between real Axios endpoints (`frontend/src/services/apiClient.js`) and Phase 1 mock services (`frontend/src/services/mockApi.js`).
  - Enforced the explicit voice-reference banner (`"Your uploaded recording is used only as a voice reference. It is not used to generate presentation content."`) and consent checkbox validation.
- **Verification Results:**
  - `npm run lint` (`oxlint`): **0 warnings, 0 errors** across 30 files.
  - `npm run build` (`vite build`): **Success** (`dist/index.html`, CSS 61.10 kB, JS 445.50 kB).
  - HTTP smoke check on Vite dev server (`http://localhost:5173/`): **HTTP 200**.
  - Live Chrome DevTools browser walkthrough was not available in this session (`chrome_devtools` MCP unavailable); interactive UI walkthrough recommended via `cd frontend && npm run dev`.
- **Next Phase:** Phase 2 — Django, DRF & MySQL 8 Foundation (Architecture revised from PostgreSQL/Docker/S3 to local MySQL 8 InnoDB + local private file storage + prototype ThreadPoolExecutor runner).

---

## Phase 2 — Django Backend Refactoring, Auth & MySQL 8 Foundation
- **Date:** 2026-11-26
- **Status:** Completed — Awaiting User Approval to Begin Phase 3
- **Summary of Work Completed:**
  - Refactored Django models to the approved 9-table MySQL 8 (InnoDB) design (`User`, `Project`, `VoiceProfile`, `VoiceConsentRecord`, `Slide`, `Narration`, `GenerationJob`, `RenderedFile`, `ResearchSource`) plus `AuditEvent`.
  - Updated `backend/projects/serializers.py` and `backend/tests/test_models.py` for the refactored models and constraints; resolved `mysql.W003` unique field lengths (`max_length=255`).
  - Configured `backend/config/settings.py` for MySQL 8 (`InnoDB`, `utf8mb4`, `STRICT_TRANS_TABLES`), `MEDIA_ROOT` (`./media`), Argon2 password hashing, session/CSRF auth, and safe error envelopes.
  - Created Python 3.12.10 `.venv`, installed `backend/requirements.txt`, generated initial migrations, and migrated MySQL database `voicepresenter_ai`.
  - Connected React frontend (`frontend/src/services/index.js`, `apiClient.js`, `DashboardPage.jsx`, `LoginPage.jsx`) to real Django Auth and Project APIs and removed `mockAuthApi` and `mockProjectsApi`.
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations` & `migrate` -> **All initial migrations applied to MySQL 8 `voicepresenter_ai`**.
  - `pytest` -> **5 passed** (`test_auth.py`, `test_projects.py`, `test_models.py`).
  - Live HTTP round-trip (`GET /api/health/`, `POST /api/auth/register`, `POST /api/projects`, `GET /api/projects`, `DELETE /api/projects/{id}`) -> **All passed against MySQL 8**.
  - Frontend `npm run lint` (`oxlint`) & `npm run build` (`vite build`) -> **Passed**.
- **Next Phase:** Phase 3 — Private `media/` Storage, Secure Voice Upload & Consent (requires `FFmpeg` / `FFprobe`).

---

## Phase 3 — Private Media Storage, Secure Voice Upload & Consent
- **Date:** 2026-11-26
- **Status:** Completed — Awaiting User Approval to Begin Phase 4
- **Summary of Work Completed:**
  - Extracted FFmpeg 9.1 (`ffmpeg.exe`, `ffprobe.exe`) and added its `bin` folder to the User `PATH`.
  - Implemented modular `StorageBackend` and `LocalPrivateStorageBackend` in `backend/storage/backends.py` storing private files under `media/voice_references/<user_id>/<project_id>/` (with path-traversal protection and safe error-checked deletion).
  - Implemented `VoiceConsentRecord` recording and `require_valid_voice_consent` gate in `backend/consent/services.py`.
  - Implemented MP3 & WAV validation in `backend/uploads/validators.py` (extension, size, MIME type, magic bytes, and `ffprobe` codec/stream/duration inspection; zero ASR/transcription).
  - Implemented `GET/POST/DELETE /api/projects/{id}/voice-reference`, `GET /api/voice-profiles`, `GET/DELETE /api/voice-profiles/{profile_id}`, and authenticated private streaming `GET /api/voice-profiles/{profile_id}/audio` (`Cache-Control: private, no-store`).
  - Updated `ProjectDetailView.perform_destroy` to clean up local media files upon project deletion, and added `logger.exception` in `config/exceptions.py` for internal 500 diagnostics without leaking stack traces.
  - Connected React `VoiceUploadPage.jsx`, `SettingsPage.jsx`, and `services/apiClient.js` to the real Voice Upload, Consent, Playback, Profile Listing, and Deletion APIs (removed upload/delete mocks from `mockApi.js`).
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations --check --dry-run` -> **No schema changes needed**.
  - `pytest` (`11` tests across `test_auth.py`, `test_projects.py`, `test_models.py`, `test_voice_upload.py`, `test_no_transcription_guard.py`) -> **11 passed in 9.06s** (covering WAV/MP3 upload, stream bytes, invalid formats, spoofed headers, size/duration limits, missing consent, unauthorized/cross-user 403/404 isolation, safe deletion & simulated disk-failure rollback safety, zero ASR imports, and zero public `media/` routes).
  - Frontend `npm run lint` (`oxlint`: 0 warnings, 0 errors across 30 files) & `npm run build` (`vite build`) -> **Passed**.
- **Remaining Notes:**
  - ElevenLabs TTS, Gemini, and Tavily integrations are intentionally deferred to Phases 4 & 6.
- **Next Phase:** Phase 4 — AI Content & Tavily Research Engine.

---

## Phase 4 — AI Content Generation and Tavily Research Engine
- **Date:** 2026-11-26
- **Status:** Completed — Awaiting User Approval to Begin Phase 5
- **Summary of Work Completed:**
  - Installed `google-genai 1.75.0`, `tavily-python 0.8.5`, and `pydantic 2.14.4` in `.venv` and updated `backend/requirements.txt`.
  - Added canonical JSON schema `shared/schemas/presentation.schema.json` and Pydantic v2 validation models in `backend/content/schemas.py` (enforcing unique `slide_order`, non-empty title/bullets/explanation/narration, and duration estimation).
  - Implemented provider-independent research service + `TavilyResearchAdapter` (`backend/content/research_adapter.py`) with URL normalization, deduplication, relevance filtering, and safe error mapping.
  - Implemented provider-independent LLM service + `GeminiContentAdapter` (`backend/content/llm_adapter.py`) using Gemini structured JSON output (`response_schema`), retry-on-schema-error, and quota/auth error handling.
  - Implemented `content/services.py`, `jobs/runner.py` (prototype `ThreadPoolExecutor`), `content/views.py`, `content/urls.py`, `jobs/views.py`, `jobs/urls.py`, and additive `Project` fields (`style`, `requested_slide_count`, `additional_instructions`, `learning_objectives_json`, `quality_checks_json`) with migration `projects/0002_...`.
  - Connected React `NewProjectPage.jsx`, `TopicConfigPage.jsx`, `OutputFormatPage.jsx`, `ContentReviewPage.jsx`, `apiClient.js`, and `services/index.js` to the real Tavily + Gemini content generation, polling, draft retrieval, editing, regeneration, and deletion APIs (removed `mockContentApi`).
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations` & `migrate` -> Applied `projects.0002_project_additional_instructions_and_more` cleanly to MySQL 8.
  - `pytest` (`17` tests across Phase 2, 3, and 4 including `test_content_engine.py` and `test_content_isolation.py`) -> **17 passed in 21.61s**.
  - Frontend `npm run lint` (`oxlint`: **0 warnings, 0 errors** across 30 files) & `npm run build` (`vite build`) -> **Passed**.
  - Live API smoke check: `TavilyResearchAdapter` **succeeded live** (returned 3 sources from `preprints.org`, `altenergymag.com`, `renewable-world.org`); `GeminiContentAdapter` returned `403 Forbidden` -> safely mapped to `LLM_AUTH_ERROR` (user should verify `GEMINI_API_KEY` and `GEMINI_MODEL` in `backend/.env`).
- **Next Phase:** Phase 5 — Script Review & Draft Approval Gate.

---

## Phase 5 — Script Review & Approval Gate
- **Date:** 2026-11-26
- **Status:** Completed — Awaiting User Approval to Begin Phase 6
- **Summary of Work Completed:**
  - Added `Project.ApprovalStatus` (`DRAFT`, `UNDER_REVIEW`, `APPROVED`, `CHANGES_REQUESTED`), `approval_status`, `approved_version`, and `review_notes` to `backend/projects/models.py` (migration `projects/0003_project_approval_status_project_approved_version_and_more.py` applied to MySQL 8) and exposed them in `backend/projects/serializers.py`.
  - Preserved UUID `id` on each slide in `PresentationSlideDocumentSchema` (`backend/content/schemas.py`) so slide-level endpoints operate cleanly on immutable draft versions.
  - Added version-cloning slide/narration services (`edit_slide_as_new_version`, `add_slide_as_new_version`, `delete_slide_as_new_version`, `reorder_slides_as_new_version`, `list_draft_versions`, `restore_draft_version`) and explicit review/approval state services (`submit_draft_for_review`, `approve_active_draft`, `request_draft_changes`, `require_approved_presentation_draft`, `_invalidate_project_approval`) in `backend/content/services.py`.
  - Added Phase 5 REST endpoints in `backend/content/views.py` & `urls.py` (`POST /slides`, `PATCH`/`DELETE /slides/{slide_id}`, `PATCH /slides/{slide_id}/narration`, `POST /slides/reorder`, `GET /draft/versions`, `POST /draft/versions/{version}/restore`, `POST /draft/submit-review`, `POST /approve-draft`, `POST /draft/request-changes`) and added `GenerateOutputGateView` (`POST /api/projects/{project_id}/generate-output`) in `backend/jobs/views.py` & `urls.py` so `content` retains its strict isolation from `consent`/`uploads`.
  - Built the 3-tab React review workspace in `frontend/src/features/content-review/ContentReviewPage.jsx` (`Slide Editor` with drag-and-drop & Up/Down reorder plus add/delete, `Narration Script` with word count, approximate speaking duration, and empty/long script warnings, and `Full Preview` with slide navigator, sources, and summary), `Draft Versions` sidebar (view/restore snapshots), approval workflow controls, and updated `StatusBadge.jsx`, `apiClient.js`, and `VoicePreviewPage.jsx` (blocking voice synthesis UI until `approval_status === 'APPROVED'`).
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations --check --dry-run` -> **No changes detected**.
  - `pytest` (`20` tests across `test_auth.py`, `test_projects.py`, `test_models.py`, `test_voice_upload.py`, `test_no_transcription_guard.py`, `test_content_engine.py`, `test_content_isolation.py`, and `test_review_approval.py`) -> **20 passed in 11.36s** (AI content tests mock Gemini/Tavily).
  - Frontend `npm.cmd run lint` (`oxlint`: **0 warnings, 0 errors** across 30 files) & `npm.cmd run build` (`vite build`) -> **Passed** (`dist/assets/index-C95ft43k.js`).
- **Known Issues / Pre-Phase 6 Notes:**
  - Safe diagnostic on `backend/.env` showed `GET /v1beta/models` returns `HTTP 200` (with `gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-3-flash-preview` available; `GEMINI_MODEL=gemini-3.8-flash` is not an available model name), while `POST :generateContent` returns `HTTP 403 Forbidden` due to API key/project restrictions.
- **Next Phase:** Phase 6 — Voice Cloning & Speech Synthesis (ElevenLabs) upon user approval.

---

## Hugging Face ZeroGPU F5-TTS (`JOSHUACSE/voice-cloner-f5-tts`) Integration
- **Date:** 2026-12-01
- **Status:** Completed (Mocked suite passing; live `check_connection()` & first live WAV synthesis passed, subsequent call hit anonymous ZeroGPU quota without `HF_TOKEN`)
- **Summary of Work Completed:**
  - Added `gradio_client>=1.5,<2.0` to `backend/requirements.txt` (removed unused `requests` dependency).
  - Replaced Colab/Cloudflare environment settings (`F5_TTS_API_URL`, `F5_TTS_API_KEY`, etc.) with `HF_F5_ENABLED`, `HF_F5_SPACE_ID=JOSHUACSE/voice-cloner-f5-tts`, `HF_F5_API_NAME=/generate`, `HF_F5_TIMEOUT_SECONDS=180`, `HF_F5_MAX_CONCURRENCY=2`, and optional server-only `HF_TOKEN` across `backend/config/settings.py`, `.env.example`, and `backend/.env`.
  - Created `backend/voice/huggingface_f5_service.py` (removing legacy `backend/voice/f5_tts_service.py`), implementing `generate_audio(...)` and `check_connection()` via `gradio_client.Client` and `handle_file`, isolated per-request `TemporaryDirectory` staging/download cleanup, `BoundedSemaphore` concurrency limiting, strict WAV header/frame validation, and ZeroGPU quota/queue/timeout/auth/unavailable error mapping.
  - Updated `backend/voice/tts_adapter.py`, `backend/voice/services.py`, `backend/voice/views.py`, `backend/jobs/views.py`, `frontend/src/features/voice-reference/VoicePreviewPage.jsx`, `frontend/src/services/index.js`, and documentation (`Docs/F5_TTS_INTEGRATION.md`, `Docs/API_DESIGN.md`, `README.md`) including public vs. private Space security evaluation.
  - Updated `backend/tests/test_voice_synthesis.py` covering Voice A -> Voice B -> Voice A dynamic forwarding, error conditions, temp file cleanup, storage/playback/history, cross-user isolation, and optional live Space testing (`RUN_LIVE_HF_F5_TEST=1`).

---

## Colab F5-TTS `POST /generate` Multipart Voice-Cloning Integration
- **Date:** 2026-12-01
- **Status:** Completed & Verified Live Against Colab Cloudflare Quick Tunnel
- **Summary of Work Completed:**
  - Added `F5_TTS_API_KEY` to `backend/config/settings.py`, `.env.example` (placeholder only), and `backend/.env`, plus `requests>=2.32,<3.0` in `backend/requirements.txt`.
  - Created `backend/voice/f5_tts_service.py` implementing `generate_audio(reference_audio, reference_text, target_text)` and `check_connection()` using `POST {F5_TTS_API_URL}/generate` (`multipart/form-data` with `reference_audio` binary file, `reference_text`, `target_text`), `X-API-Key` header, strict connect/read timeouts, RIFF/WAVE validation, request-ID structured logging, and zero secret/path leakage.
  - Updated `F5TTSAdapter` (`backend/voice/tts_adapter.py`) and `backend/voice/services.py` / `views.py` to enforce user ownership, `VoiceConsentRecord`, non-empty `reference_text`, per-request private file streaming (`storage.open_file` per slide, never cached/fixed voice), and optional `voice_profile_id` selection.
  - Added `reference_text` capture on upload (`uploads/services.py`, `uploads/views.py`) and `POST /api/projects/{project_id}/voice-reference/select` (`uploads/urls.py`) to reuse an existing owned authorized `VoiceProfile`.
  - Updated React (`frontend/src/services/apiClient.js`, `VoiceUploadPage.jsx`, `VoicePreviewPage.jsx`) to support reference transcript input/confirmation, selecting an existing authorized voice profile, target text display, loading/progress states, meaningful errors, and WAV playback/download.
  - Added comprehensive tests in `backend/tests/test_voice_synthesis.py` covering Voice A -> Voice B -> Voice A dynamic forwarding, missing config, invalid API key (`401`), connection failure, timeout (`ReadTimeout`), invalid WAV response, missing `reference_text`, multi-user isolation, and cross-user access blocks.
  - Added `Docs/F5_TTS_INTEGRATION.md` and updated `Docs/API_DESIGN.md` & `README.md`.
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations --check --dry-run` -> **No changes detected**.
  - `pytest backend/tests` (with `RUN_LIVE_F5_TTS_TEST=1`) -> **32 passed** (31 automated unit/integration/security tests + 1 live Colab `POST /generate` multipart test over Cloudflare returning valid `RIFF`/`WAVE` audio).
  - `check_connection()` against live `F5_TTS_API_URL` -> **`CONNECTED`** (`POST /generate`, `multipart/form-data`, `reference_audio`, `reference_text`, `target_text`, `X-API-Key`).
  - Frontend `npm.cmd run lint` (`oxlint`: **0 warnings, 0 errors** across 30 files) & `npm.cmd run build` -> **Passed**.

---

## Colab F5-TTS Integration (Replacing Previous Voice-Cloning & Fallback TTS Engines)
- **Date:** 2026-11-29
- **Status:** Completed & Verified Live Against Colab Cloudflare Quick Tunnel
- **Discovered Colab API Contract (`GET /openapi.json` -> `HTTP 200`):**
  - Endpoint: `POST /tts` (`application/json`) accepting `SimpleTTSRequest` (`text`: required string, `seed`: optional integer default `1234`), returning `HTTP 200` `audio/wav` (PCM 16-bit mono 24 kHz RIFF WAV).
  - `/health`, `/config`, `/info`, `/clone` do not exist (`404`); reference audio and transcript are not exposed in `SimpleTTSRequest` (Colab uses its server-side configured reference voice).
- **Summary of Work Completed:**
  - Configured Django-only `F5_TTS_*` settings (`F5_TTS_ENABLED`, `F5_TTS_API_URL`, `F5_TTS_CONNECT_TIMEOUT`, `F5_TTS_READ_TIMEOUT`, `F5_TTS_DEFAULT_SEED`, `F5_TTS_MAX_RETRIES`, `ENABLE_VOICE_SYNTHESIS`) in `backend/config/settings.py` and `.env.example` placeholders.
  - Removed all previous voice-cloning and fallback TTS engines (ElevenLabs, Fish Audio, and Groq Orpheus TTS) from `backend/voice/tts_adapter.py`, `backend/voice/services.py`, `backend/voice/views.py`, `backend/voice/urls.py`, `backend/projects/models.py` (`projects/0008`), `backend/uploads/models.py` (`uploads/0005`), `backend/projects/serializers.py`, `backend/uploads/serializers.py`, and `frontend/src/`.
  - Implemented `F5TTSAdapter` (`backend/voice/tts_adapter.py`) with OpenAPI connection checking (`GET /openapi.json`), strict connect/read timeouts, transient tunnel retry handling, zero silent fallback, and WAV integrity validation.
  - Added authenticated `GET /api/f5-tts/status` & `GET /api/projects/{project_id}/f5-tts/status`, preserved voice upload, consent verification (`VoiceConsentRecord`), owner authorization, optional `reference_text` storage (`PATCH /api/projects/{project_id}/voice-profile`), job status polling, and private WAV storage under `media/generated_audio/`.
  - Updated Voice Studio (`frontend/src/features/voice-reference/VoicePreviewPage.jsx`, `frontend/src/services/apiClient.js`, `frontend/src/services/index.js`) with Colab connection check status, seed & optional reference transcript inputs, per-slide generation status, and authenticated WAV playback/download/deletion.
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations --check --dry-run` -> **No changes detected** (`projects/0008` & `uploads/0005` applied to MySQL 8).
  - `pytest` (`26` tests across auth, models, projects, voice upload, no-transcription privacy guards, content engine, review/approval, content isolation, and F5-TTS connection/contract/timeouts/gates/storage/playback/isolation in `tests/test_voice_synthesis.py`) -> **26 passed in 71.17s**.
  - Live Colab F5-TTS end-to-end API test via Django (`F5_TTS_API_URL` from `backend/.env`):
    - `GET /api/projects/{id}/f5-tts/status` -> **`200 CONNECTED`** (`POST /tts`, `SimpleTTSRequest`).
    - `POST /api/projects/{id}/narration/generate` -> **`202 COMPLETED` (`1/1`)**, calling `POST /tts` -> **`200 OK`**, saving private `244,268`-byte WAV (`pcm_s16le`, `24000` Hz, mono, `5.088s` via `ffprobe`) under `media/generated_audio/`, streamed (`200`, `audio/wav`, `private, no-store`), and cleaned up cleanly via `DELETE /api/narrations/{id}/audio` (`204`).
  - Frontend `npm.cmd run lint` (`oxlint`: **0 warnings, 0 errors** across 30 files) & `npm.cmd run build` (`vite build`) -> **Passed**.

---

## Phase 6 — ElevenLabs Voice Cloning & Narration Generation
- **Date:** 2026-11-27
- **Status:** Completed — Awaiting User Approval to Begin Phase 7
- **Summary of Work Completed:**
  - Verified prerequisites (`Phase 3` upload/consent, `Phase 4` Tavily + Groq migration with 22 passing tests, `Phase 5` approval gate, and `ELEVENLABS_API_KEY` + `ELEVENLABS_MODEL_ID=eleven_multilingual_v2` present in `backend/.env`).
  - Added backend-only ElevenLabs configuration (`TTS_PROVIDER`, `ELEVENLABS_API_KEY`, `ELEVENLABS_MODEL_ID`, `ELEVENLABS_BASE_URL`, `ELEVENLABS_TIMEOUT_SECONDS`, `ELEVENLABS_MAX_RETRIES`, `ENABLE_VOICE_SYNTHESIS`, `voice_synthesis` throttle rate) in `backend/config/settings.py`.
  - Extended `VoiceProfile` (`uploads/models.py` + `uploads/0002`), `Narration` (`content/models.py` + `content/0002`), and `GenerationJob` (`jobs/models.py` + `jobs/0002`) with cloning status/timestamps/errors, per-slide audio status/MIME/size/duration/timestamps/errors, and `VOICE_NARRATION` job progress tracking (`progress_completed`, `progress_total`).
  - Implemented `TTSProviderAdapter` & `ElevenLabsTTSAdapter` (`backend/voice/tts_adapter.py`) using official ElevenLabs Instant Voice Cloning (`POST /v1/voices/add`), Text-to-Speech (`POST /v1/text-to-speech/{voice_id}`), and provider voice deletion (`DELETE /v1/voices/{voice_id}`), with bounded exponential backoff retries, `Retry-After` respect on `429`, zero retry on `401`/`403`, and secret-safe error mapping.
  - Implemented `backend/voice/services.py`, `backend/voice/views.py`, `backend/voice/urls.py`, and mounted `/api/` routes in `backend/config/urls.py`:
    - `GET /api/projects/{project_id}/voice-profile` & `POST /api/projects/{project_id}/voice-profile/clone` (validates consent, ownership, explicit `cloning_authorized`, prevents duplicate cloning `409`, stores `provider_voice_id`).
    - `DELETE /api/projects/{project_id}/voice-profile/provider` & `DELETE /api/voice-profiles/{profile_id}/provider` (explicit provider-side deletion confirmed via API before updating DB).
    - `POST /api/projects/{project_id}/narration/generate`, `GET /api/projects/{project_id}/narration/jobs/latest`, `GET /api/projects/{project_id}/narrations`, `GET/DELETE /api/narrations/{narration_id}/audio` (requires active `APPROVED` presentation draft + valid consent + `READY` cloned voice, generates private MP3 tracks under `media/generated_audio/`, never alters approved script text, and handles safe deletion rollback).
  - Connected React (`VoicePreviewPage.jsx`, `apiClient.js`, `services/index.js`, `StatusBadge.jsx`, removed `mockVoiceApi` from `mockApi.js`) to live cloning authorization, provider voice deletion, per-slide progress, authenticated audio playback, download, per-slide/full regeneration, and local audio deletion.
  - Added optional **Existing ElevenLabs Voice Fallback** (`GET /api/projects/{project_id}/tts-voices` via ElevenLabs `GET /v1/voices`, `POST /api/projects/{project_id}/tts-voices/select`, `Project.tts_voice_mode` / `fallback_tts_*` via `projects/0004`, `Narration.audio_voice_source` / `audio_voice_label` via `content/0003`) while keeping custom voice cloning unchanged, strictly distinguishing existing vs cloned voices, and surfacing ElevenLabs plan restrictions (`TTS_PLAN_REQUIRED`) clearly.
  - Added optional **Groq Orpheus TTS Provider** (`GroqOrpheusTTSAdapter` in `backend/voice/tts_adapter.py`, `Project.tts_provider` & `TtsVoiceMode.GROQ` via `projects/0005`, `GROQ_TTS_MODEL=canopylabs/orpheus-v1-english`, `GROQ_TTS_VOICE=autumn`, `.env.example`), supporting 6 English preset voices (`autumn`, `diana`, `hannah`, `austin`, `daniel`, `troy`), `/models` verification, <=195-char chunking with `wave` WAV concatenation, `model_terms_required` (`TTS_TERMS_REQUIRED`) handling, zero silent fallback across providers, and Voice Studio provider tabs.
  - Added optional **Fish Audio Hosted Voice Cloning & Instant Reference TTS Provider** (`FishAudioTTSAdapter` in `backend/voice/tts_adapter.py` using `POST /v1/tts` with `model: s2.1-pro-free`, `format: mp3`, and `Content-Type: application/msgpack` `references` for **Instant Reference Cloning** without requiring a `POST /model` slot, plus optional persistent `POST /model`, `GET /model?self=true`, and `DELETE /model/{id}`):
    - Added `VoiceProfile.fish_cloning_mode` & `fish_reference_text` (`uploads/0004`), `Project.TtsVoiceMode.FISH_INSTANT` (`projects/0007`), pure-Python `_msgpack_pack` serializer (zero extra dependencies, JSON base64 `references` rejected by Fish API with `400`), optional user-supplied reference transcript (`no ASR/transcription`), and automatic in-memory `<=25s` mono 64 kbps MP3 slicing (`_prepare_fish_instant_reference_bytes` in `backend/voice/services.py`) for long/large recordings (>30s or >512 KB) to prevent `/v1/tts` upload/conditioning timeouts.
    - Preserved separate Fish Audio consent & privacy disclosure (`VoiceConsentRecord.provider="fish_audio"`, `disclosure_accepted=True`) and updated Voice Studio (`VoicePreviewPage.jsx`, `apiClient.js`).
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations --check --dry-run` -> **No changes detected** (`uploads/0004` & `projects/0007` applied to MySQL 8).
  - `pytest` (`33` tests across auth, models, projects, voice upload, no-transcription privacy guards, content engine, review/approval, ElevenLabs, Groq Orpheus, and Fish Audio Persistent & Instant MessagePack flows in `tests/test_voice_synthesis.py`) -> **33 passed in 25.33s**.
  - Live Fish Audio API verification (`s2.1-pro-free`, `FISH_API_KEY` from `backend/.env`):
    - Verified `POST /v1/tts` (`Content-Type: application/msgpack`) with the user's authorized MP3 (`VoiceProfile 9079459c-20c8-4854-9c93-0202b257384a`, 107.04s / 1,877,613 bytes): raw 107s upload timed out (`TTS_UNAVAILABLE`), while `_prepare_fish_instant_reference_bytes` in-memory slice (200,493 bytes) succeeded with **`HTTP 200 OK`**, producing a verified `126,640`-byte mono MP3 (`7.915s`, 44.1 kHz, 128 kbps via `ffprobe`) saved at `backend/media/generated_audio/live_fish_instant_test.mp3`.
  - Frontend `npm.cmd run lint` (`oxlint`: **0 warnings, 0 errors** across 30 files) & `npm.cmd run build` (`vite build`) -> **Passed**.
- **Next Phase:** Phase 7 — Slide Deck Generation (PowerPoint `.pptx`) upon user approval.

---

## Phase 4/5 Maintenance — Groq Default LLM Integration (Retaining Optional Gemini)
- **Date:** 2026-11-27
- **Status:** Completed — Awaiting User Approval to Begin Phase 6
- **Summary of Work Completed:**
  - Configured **Groq** (`LLM_PROVIDER=groq`, `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL`, `GROQ_TIMEOUT_SECONDS`, `GROQ_MAX_RETRIES`, `GROQ_VERIFY_MODEL`) in `backend/config/settings.py` (reading strictly from `backend/.env`), pinned `httpx>=0.28,<1.0` in `backend/requirements.txt`, and retained `GEMINI_API_KEY` / `GEMINI_MODEL` for optional `LLM_PROVIDER=gemini` use.
  - Replaced hardcoded Gemini selection in `backend/content/llm_adapter.py` with `get_llm_adapter()` factory routing (`"groq"` -> `GroqContentAdapter`, `"gemini"` -> `GeminiContentAdapter`).
  - Implemented `GroqContentAdapter` against Groq's OpenAI-compatible REST endpoints (`GET /models` + `POST /chat/completions` with `response_format={"type": "json_object"}`), adding:
    - Active model verification (`verify_model_available`) against `/models` before generation (catching unavailable/deprecated models as `LLM_MODEL_UNAVAILABLE`).
    - Bounded retries with exponential backoff, honoring `Retry-After` headers on `429`, **never** retrying `401`/`403` authentication errors (`LLM_AUTH_ERROR`), and clean timeout/quota/schema repair handling (`LLM_TIMEOUT`, `LLM_QUOTA_EXCEEDED`, `INVALID_AI_RESPONSE`).
  - Preserved `TavilyResearchAdapter`, `LLMGeneratedPresentationSchema` / `PresentationDocumentSchema` Pydantic validation, `persist_generated_presentation`, Phase 5 approval workflow, voice upload/consent flows, and strict voice-privacy guards; updated provider-neutral progress/notice text in `backend/content/services.py`, `NewProjectPage.jsx`, `OutputFormatPage.jsx`, and `ContentReviewPage.jsx`.
  - Replaced literal key strings in `.env.example` with safe placeholders and documented all `GROQ_*` and `LLM_PROVIDER` variables.
  - Updated `backend/tests/test_content_engine.py` and `backend/tests/test_content_isolation.py` with mocked Groq HTTP tests covering end-to-end generation/regeneration/edit/delete, factory routing (`groq` vs `gemini`), unavailable model detection, non-retried `401`, `429` `Retry-After` + exponential backoff, timeouts, and voice-privacy isolation.
- **Verification Results:**
  - `python manage.py check --database default` -> **0 issues**.
  - `python manage.py makemigrations --check --dry-run` -> **No changes detected**.
  - `pytest` (`22` tests across `test_auth.py`, `test_projects.py`, `test_models.py`, `test_voice_upload.py`, `test_no_transcription_guard.py`, `test_content_engine.py`, `test_content_isolation.py`, and `test_review_approval.py`) -> **22 passed in 10.35s** (LLM and Tavily HTTP calls mocked in tests).
  - Frontend `npm.cmd run lint` (`oxlint`: **0 warnings, 0 errors** across 30 files) & `npm.cmd run build` (`vite build`) -> **Passed** (`dist/assets/index-DdCK8wsD.js`).
- **Remaining Environment Notes:**
  - `backend/.env` did not have `GROQ_API_KEY` saved at check time; set `GROQ_API_KEY` (and confirm `GROQ_MODEL`, default `llama-3.3-70b-versatile`) in `backend/.env` to run live Groq `/models` verification and content generation.
- **Next Phase:** Phase 6 — Voice Cloning & Speech Synthesis (ElevenLabs) upon user approval.

---
- **Summary of Changes:**
  - Replaced PostgreSQL with **MySQL 8 (InnoDB, `utf8mb4`)** using `mysqlclient` across `backend/config/settings.py`, `backend/requirements.txt`, `.env.example`, `README.md`, and all `Docs/*.md` files.
  - Removed unused `docker-compose.yml` (prototype uses local MySQL 8, local `media/`, and local dev servers without Docker).
  - Created private `media/` directory structure (`voice_references/`, `generated_audio/`, `presentations/`, `videos/`, `temporary/`) and added `media/` to `.gitignore`.
  - Documented 9 relational MySQL tables (`User`, `Project`, `VoiceProfile`, `VoiceConsentRecord`, `Slide`, `Narration`, `GenerationJob`, `RenderedFile`, `ResearchSource`) in `Docs/DATABASE_DESIGN.md`.
  - Locked prototype decisions: React + JavaScript (`.jsx`) kept; **Tavily** selected for Research/Search; **ElevenLabs** selected for TTS behind provider-independent adapters.
  - Preserved all core requirements, including the strict non-negotiable voice privacy rule (no ASR/transcription of reference audio; never pass audio to Gemini or Tavily).
- **Summary of Work Completed:**
  - Read and analyzed `Docs/VoicePresenter_AI_Complete_Project_Specification.docx` in full (Sections 1–23).
  - Checked local developer workstation tooling (`node` and `npm` present; `git`, `py`/`python`, `docker`, and `ffmpeg` not yet installed or on `PATH`).
  - Created core architecture, planning, and governance documentation:
    - `DEVELOPMENT_PLAN.md`
    - `SYSTEM_ARCHITECTURE.md`
    - `DATABASE_DESIGN.md`
    - `API_DESIGN.md`
    - `AI_PIPELINE.md`
    - `VOICE_PROCESSING_RULES.md`
    - `DEVELOPMENT_LOG.md`
    - `TESTING_CHECKLIST.md`
    - `.env.example`
    - `README.md`
- **Known Environment Gaps / Action Items Before Phase 1 & 2:**
  1. Install `git`, Python 3.11 or 3.12 (`py` launcher), Docker Desktop, and FFmpeg on Windows.
  2. Select and obtain commercial API credentials for:
     - Gemini API (`GEMINI_API_KEY`)
     - Web Search / Retrieval API (`SEARCH_API_KEY`)
     - Commercially licensed Voice-Cloning TTS Provider (`TTS_PROVIDER`, `TTS_API_KEY`, `TTS_MODEL_ID`)
     - Private S3-compatible object storage (MinIO in local dev; AWS S3 / Cloudflare R2 / GCS S3-interop in staging/prod).
- **Next Phase:** Phase 1 — Frontend Shell (`React + TypeScript + Vite + Tailwind CSS`) upon user approval.
