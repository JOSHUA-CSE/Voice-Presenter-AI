# VoicePresenter AI — API Design (MySQL 8 Prototype)

> **Base Path:** `/api`  
> **Authentication:** Django Session Cookies + CSRF (`GET /api/auth/csrf`); every project, voice, draft, job, and download endpoint enforces `IsAuthenticated` and `IsProjectOwner`.

---

## 1. Security & Error Conventions

- **Ownership Isolation:** Accessing another user's project, `VoiceProfile`, `Slide`/`Narration` draft, `GenerationJob`, or `RenderedFile` returns `404 Not Found` (preventing resource enumeration).
- **Safe Error Envelope:**
  ```json
  {
    "error": {
      "code": "VALIDATION_ERROR",
      "message": "Actionable user-safe description.",
      "details": {}
    }
  }
  ```

---

## 2. REST Endpoints

### 2.1 Authentication & Profile (`accounts`)
| Method & Path | Purpose | Auth | Request / Response Summary |
| :--- | :--- | :--- | :--- |
| `GET /api/auth/csrf` | Issue CSRF cookie for SPA | Public | `200 {csrfToken}` |
| `POST /api/auth/register` | Create `User` account | Public | Body: `{email, password, full_name}` -> `201 {user}` |
| `POST /api/auth/login` | Authenticate `User` | Public | Body: `{email, password}` -> `200 {user}` |
| `POST /api/auth/logout` | End session | Auth | `204 No Content` |
| `GET /api/auth/me` | Fetch current user profile | Auth | `200 {id, email, full_name, retention_hours, synthetic_disclosure_enabled}` |
| `PATCH /api/auth/me` | Update profile/retention settings | Auth | Body: `{full_name?, retention_hours?, synthetic_disclosure_enabled?}` -> `200 {user}` |

### 2.2 Projects (`projects`)
| Method & Path | Purpose | Request / Response Summary |
| :--- | :--- | :--- |
| `GET /api/projects` | List owned `Project` records | `200 [{id, title, topic, output_format, status, updated_at, ...}]` |
| `POST /api/projects` | Create `Project` | Body: `{topic, title?, language, audience, target_duration_seconds, output_format, theme}` -> `201 {project}` |
| `GET /api/projects/{id}` | Retrieve `Project` + voice summary | `200 {project}` |
| `PATCH /api/projects/{id}` | Update topic/format/theme settings | `200 {project}` |
| `DELETE /api/projects/{id}` | Delete `Project` & purge local files | `204 No Content` |

### 2.3 Voice Profiles & Consent (`uploads`, `consent`) — No ASR Allowed
| Method & Path | Purpose | Request / Response Summary |
| :--- | :--- | :--- |
| `POST /api/projects/{id}/voice-reference` | Record `VoiceConsentRecord` + upload `VoiceProfile` | `multipart/form-data`: `audio_file`, `consent_confirmed=true`, `authorization_type`, `consent_text_version`, `reference_text?` -> `201 {id, duration_seconds, reference_text, expires_at}` |
| `POST /api/projects/{id}/voice-reference/select` | Reuse an existing owned `VoiceProfile` on this project | Body: `{voice_profile_id, consent_confirmed?, reference_text?}` -> `200 {voice_profile}` |
| `DELETE /api/projects/{id}/voice-reference` | Purge `VoiceProfile` file & cache | `204 No Content` |
| `GET /api/voice-profiles` | List owned active `VoiceProfile` recordings | `200 [{id, project_id, project_title, reference_text, ...}]` |
| `GET / PATCH /api/projects/{id}/voice-profile` | Retrieve or update `reference_text` on active profile | Body (`PATCH`): `{reference_text, voice_profile_id?}` -> `200 {voice_profile}` |

### 2.4 Content Drafts, Slides, Narrations & Sources (`content`)
| Method & Path | Purpose | Request / Response Summary |
| :--- | :--- | :--- |
| `POST /api/projects/{id}/generate-content` | Queue topic-only research & slide drafting | `202 {job_id, state: "QUEUED"}` |
| `GET /api/projects/{id}/draft` | Fetch `Slide`, `Narration`, and `ResearchSource` data | `200 {version, is_approved, approved_at, content_json}` |
| `PATCH /api/projects/{id}/draft` | Save edited slides/narrations (`draft_version + 1`) | Body: `{expected_version, content_json}` -> `200 {version, is_approved: false, content_json}` |
| `POST /api/projects/{id}/approve-draft` | Lock `Narration` & `Project.draft_approved_at` for TTS | Body: `{version}` -> `200 {version, is_approved: true, approved_at}` |

### 2.5 Voice Preview, Final Rendering & Local Private Downloads (`voice`, `jobs`, `storage`)
| Method & Path | Purpose | Request / Response Summary |
| :--- | :--- | :--- |
| `GET /api/projects/{id}/f5-tts/status` | Probe Hugging Face ZeroGPU F5-TTS Space availability from Django | `200 {connected, status, backend, space_id, contract, error_code, message}` |
| `POST /api/projects/{id}/narration/generate` | Queue F5-TTS WAV synthesis for approved slide narrations | Requires approved draft + consent + `VoiceProfile` + `reference_text` -> `202 {job_id, state: "QUEUED"}` |
| `GET /api/projects/{id}/narration/jobs/latest` | Retrieve latest `VOICE_NARRATION` job state | `200 {job}` |
| `GET /api/projects/{id}/narrations` | List per-slide scripts & synthesized WAV metadata | `200 {narrations: [...]}` |
| `GET / DELETE /api/narrations/{narration_id}/audio` | Stream/download (`?download=1`) or delete generated WAV | Authenticated owner check required (`audio/wav`, `private, no-store`) |
| `POST /api/projects/{id}/generate-output` | Queue TTS + PPTX/MP4 rendering | Requires `draft_approved_at` + active `VoiceProfile` -> `202 {job_id, state: "QUEUED"}` |
| `GET /api/projects/{id}/download` | List `RenderedFile` download URLs | `200 {primary_asset: {type, filename, url}, companion_assets: [...]}` |
| `GET /api/projects/{id}/files/{file_id}` | Stream private file from `media/` (`FileResponse`) | Authenticated owner check required (`404` for non-owners) |
| `GET /api/jobs/{job_id}` | Poll `GenerationJob` state & stage | `200 {id, project_id, task_type, state, progress_stage, error_code, error_message}` |
| `POST /api/jobs/{job_id}/cancel` | Request job cancellation | `200 {id, state: "CANCELLED"}` |
| `GET /api/health/` | Liveness & MySQL 8 check | `200 {status: "ok", db: "ok"}` |

---

## 3. Job State Machine

```text
QUEUED -> VALIDATING -> RESEARCHING -> DRAFTING -> AWAITING_USER_REVIEW
       -> GENERATING_VOICE -> (RENDERING_PPT | RENDERING_VIDEO)
       -> VALIDATING_OUTPUT -> COMPLETED

- Any active state -> FAILED (safe error_code + user-facing message)
- User cancellation -> CANCELLED
```
