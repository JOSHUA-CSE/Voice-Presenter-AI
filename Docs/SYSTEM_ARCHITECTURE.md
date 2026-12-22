# VoicePresenter AI — Revised System Architecture (MySQL 8 Prototype)

> **Stage:** College-Level Working Prototype (Local First, Modular for Future Cloud Upgrade)  
> **Architecture Pattern:** Modular Monolith (Django + DRF) + Local MySQL 8 (InnoDB) + Private `media/` Storage + Lightweight Background Worker + React (JavaScript) SPA

---

## 1. High-Level Prototype Architecture Diagram

```text
+-------------------------------------------------------------------------+
|              Browser (React + JavaScript + Vite + Tailwind CSS)         |
|    Landing | Auth | Dashboard | Wizard | Voice Ref | Review | Download  |
+------------------------------------+------------------------------------+
                                     | HTTP/REST + Session Cookie + CSRF
                                     v
+-------------------------------------------------------------------------+
|                  Django + Django REST Framework API                     |
|   accounts | projects | consent | uploads | content | voice |           |
|   rendering (ppt / video) | jobs | storage | audit                      |
+--------+---------------------------+----------------------------+-------+
         |                           |                            |
         v                           v                            v
+--------------------+   +------------------------+   +-------------------+
|   Local MySQL 8    |   | Background Task Runner |   | Private Local     |
|   (InnoDB Engine)  |   | (Prototype: Python     |   | Storage (media/)  |
|                    |   |  ThreadPoolExecutor;   |   | Organized by      |
| - User             |   |  Celery/Redis deferred |   | user_id/project_id|
| - Project          |   |  unless needed later)  |   | - voice_references|
| - VoiceProfile     |   |                        |   | - generated_audio |
| - VoiceConsentRec. |   | Runs async pipelines:  |   | - presentations   |
| - Slide / Narration|   |  1. Tavily + Gemini    |   | - videos          |
| - ResearchSource   |   |  2. ElevenLabs (NO ASR)|   | - temporary       |
| - GenerationJob    |   |  3. python-pptx/FFmpeg |   | (StorageBackend   |
| - RenderedFile     |   +-----------+------------+   |  abstraction)     |
+--------------------+               |                +-------------------+
                                     +---> Gemini API (Typed topic only)
                                     +---> Tavily Search API (Typed topic only)
                                     +---> ElevenLabs TTS API (Voice ref + approved text)
```

---

## 2. Strict Pipeline Separation (Non-Negotiable Invariant)

1. **Content & Research Pipeline (`backend/content/`):**
   - **Inputs:** User-typed `topic`, `language`, `audience`, `target_duration_seconds`, and retrieved **Tavily** `ResearchSource` results.
   - **Prohibited Inputs:** Uploaded audio recordings, `VoiceProfile` paths, or any audio-derived text. **Never send uploaded voice recordings to Gemini or Tavily.**
   - **Outputs:** Versioned `Slide`, `Narration`, and `ResearchSource` records persisted in MySQL 8.

2. **Voice Reference & TTS Pipeline (`backend/uploads/`, `backend/consent/`, `backend/voice/`):**
   - **Inputs:** Consented `VoiceProfile` audio + user-approved `Narration` text (or fixed neutral preview sentence).
   - **Initial Provider:** **ElevenLabs** behind a provider-independent `TTSProviderAdapter`.
   - **Prohibited Operations:** Speech-to-text (ASR), transcription, keyword extraction, summarization, or topic inference from the uploaded recording.
   - **Outputs:** Normalized preview audio and per-slide narration clips saved under `media/generated_audio/<user_id>/<project_id>/`.

3. **PPT Rendering Pipeline (`backend/rendering/ppt/`):**
   - **Inputs:** Approved `Slide`, `Narration`, `ResearchSource` records, generated audio files, and selected theme.
   - **Output:** Editable `.pptx` + companion audio ZIP saved under `media/presentations/<user_id>/<project_id>/` and tracked in `RenderedFile`.

4. **Video Rendering Pipeline (`backend/rendering/video/`):**
   - **Inputs:** Same approved `Slide` + `Narration` + generated audio files + theme.
   - **Output:** Synchronized 16:9 `.mp4` (H.264/AAC) + `.srt` + thumbnail via `FFmpeg` saved under `media/videos/<user_id>/<project_id>/` and tracked in `RenderedFile`.

---

## 3. Private Local `media/` Storage Structure (Prototype)

All uploaded and generated files are stored in the gitignored `media/` directory at the project root, **never exposed via public URLs**, and organized by `<user_id>/<project_id>/`:

```text
media/
├── voice_references/<user_id>/<project_id>/<uuid>.<ext>   # Consented raw & normalized audio (TTL purged)
├── generated_audio/<user_id>/<project_id>/<slide_key>.wav # Voice preview & per-slide TTS audio
├── presentations/<user_id>/<project_id>/<uuid>.pptx       # Editable PPTX & companion audio ZIP
├── videos/<user_id>/<project_id>/<uuid>.mp4               # Rendered MP4, .srt subtitles & thumbnail
└── temporary/<user_id>/<project_id>/                      # Scratch FFmpeg/PPTX build files (cleaned on finish)
```

- Access is routed strictly through authenticated, owner-checked Django endpoints (`FileResponse`).
- Storage operations sit behind a modular `StorageBackend` abstraction so Cloudflare R2 or AWS S3 can be plugged in later without rewriting views or pipelines.

---

## 4. Prototype Limitations & Future Production Upgrade Path

| Area | Prototype Implementation | Future Production Upgrade Path |
| :--- | :--- | :--- |
| **Frontend** | React + JavaScript (`.jsx`) + Vite + Tailwind | Optional incremental TypeScript adoption if team scales |
| **Database** | Local MySQL 8 (InnoDB) | Managed MySQL 8 with automated snapshots & read replicas |
| **File Storage** | Private local `media/` folder (`StorageBackend`) | Private Cloudflare R2 or AWS S3 bucket with short-lived presigned URLs |
| **Async Jobs** | In-process `ThreadPoolExecutor` + MySQL `GenerationJob` | Celery + Redis with separate `content`, `voice`, and `media` worker queues |
| **Hosting** | Local Vite (`:5173`) + Django (`:8000`) | HTTPS reverse proxy + CDN for static SPA + separate media worker nodes |
