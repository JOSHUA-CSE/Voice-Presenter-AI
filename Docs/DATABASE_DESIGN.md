# VoicePresenter AI — MySQL 8 Database Design (InnoDB)

> **Database Engine:** MySQL 8.0+ with **InnoDB** storage engine and `utf8mb4` character set  
> **Driver:** `mysqlclient` via Django ORM  
> **Storage Rule:** Store **only metadata and relative file paths** in MySQL. Never store audio, images, `.pptx`, or `.mp4` binaries as `BLOB` columns; store files privately inside `media/`.

---

## 1. Entity-Relationship Diagram (9 Core Tables)

```text
+-------------------+       1:N       +--------------------+
| accounts_user     |---------------->| projects_project   |
| (User)            |                 | (Project)          |
+-------------------+                 +---------+----------+
         |                                      |
         | 1:N                                  | 1:N (to all project-scoped entities)
         v                                      v
+---------------------------+    1:N   +-----------------------+
| consent_voiceconsentrecord|<---------| uploads_voiceprofile  |
| (VoiceConsentRecord)      | RESTRICT | (VoiceProfile)        |
+---------------------------+          +-----------+-----------+
                                                   | 0..1
         +-----------------------------------------+
         |
         v
+-------------------+   1:1   +---------------------+
| content_slide     |-------->| content_narration   |
| (Slide)           |         | (Narration)         |
+-------------------+         +---------------------+

+------------------------+    +----------------------+    +---------------------+
| content_researchsource |    | jobs_generationjob   |--->| storage_renderedfile|
| (ResearchSource)       |    | (GenerationJob)      |0..1| (RenderedFile)      |
+------------------------+    +----------------------+    +---------------------+
```

*(Supporting `audit_auditevent` table logs redacted registration, consent, voice deletion, and project deletion events independently so audit history survives project deletion without retaining biometric audio.)*

---

## 2. Core Relational Table Specifications

### 2.1 `accounts_user` (**User**)
- **Purpose:** Stores creator accounts, Argon2/PBKDF2 password hashes, and default voice retention preferences.
- **Relationships:** `1:N` -> `Project`, `VoiceConsentRecord`, `VoiceProfile`.

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | UUID |
| `email` | `VARCHAR(255)` | `UNIQUE`, `NOT NULL`, `INDEX` | Lowercase login identifier |
| `password` | `VARCHAR(255)` | `NOT NULL` | Argon2 / PBKDF2 hash |
| `full_name` | `VARCHAR(150)` | `NOT NULL`, DEFAULT `''` | Display name |
| `retention_hours` | `SMALLINT UNSIGNED` | `NOT NULL`, DEFAULT `24` | Auto-purge preference |
| `synthetic_disclosure_enabled` | `TINYINT(1)` | `NOT NULL`, DEFAULT `1` | Disclosure toggle |
| `is_active` / `is_staff` | `TINYINT(1)` | `NOT NULL` | Account flags |
| `created_at` / `updated_at` | `DATETIME(6)` | `NOT NULL` | Timestamps |

### 2.2 `projects_project` (**Project**)
- **Purpose:** Stores a user's presentation workspace, authoritative `topic`, settings, active draft version, and script approval lock.
- **Relationships:** `N:1` -> `User`; `1:N` -> `VoiceProfile`, `VoiceConsentRecord`, `Slide`, `Narration`, `ResearchSource`, `GenerationJob`, `RenderedFile`.

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | UUID |
| `user_id` | `CHAR(36)` | `FK -> accounts_user(id) ON DELETE CASCADE`, `INDEX` | Owner |
| `title` | `VARCHAR(255)` | `NOT NULL` | Project title |
| `topic` | `TEXT` | `NOT NULL` | Sole authoritative subject prompt |
| `language` | `VARCHAR(16)` | `NOT NULL`, DEFAULT `'en'` | MVP: `'en'` |
| `audience` | `VARCHAR(32)` | `NOT NULL`, DEFAULT `'general'` | `general`, `beginner`, `student`, `professional`, `expert` |
| `target_duration_seconds` | `INT UNSIGNED` | `NOT NULL`, DEFAULT `300` | Validated `60..1800` |
| `output_format` | `VARCHAR(16)` | `NOT NULL` | `'PPT'` or `'VIDEO'` |
| `theme` | `VARCHAR(32)` | `NOT NULL`, DEFAULT `'executive_slate'` | Selected visual theme |
| `status` | `VARCHAR(32)` | `NOT NULL`, DEFAULT `'DRAFT'`, `INDEX` | Workflow status |
| `active_draft_version` | `INT UNSIGNED` | `NOT NULL`, DEFAULT `1` | Preserves multi-version draft history |
| `draft_approved_at` | `DATETIME(6)` | `NULL` | Approval lock timestamp before TTS |
| `created_at` / `updated_at` | `DATETIME(6)` | `NOT NULL` | `created_at` indexed |

### 2.3 `consent_voiceconsentrecord` (**VoiceConsentRecord**)
- **Purpose:** Immutable affirmative consent record verifying speaker ownership or explicit authorization before voice upload/TTS.
- **Relationships:** `N:1` -> `User`, `N:1` -> `Project`.

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | |
| `user_id` | `CHAR(36)` | `FK -> accounts_user(id) ON DELETE CASCADE`, `INDEX` | |
| `project_id` | `CHAR(36)` | `FK -> projects_project(id) ON DELETE CASCADE`, `INDEX` | |
| `consent_text_version` | `VARCHAR(32)` | `NOT NULL` | e.g., `'v1.0-2026-11'` |
| `authorization_type` | `VARCHAR(32)` | `NOT NULL` | `'self_owned'` or `'documented_authorization'` |
| `consent_confirmed` | `TINYINT(1)` | `NOT NULL`, DEFAULT `1` | Must be `1` |
| `confirmed_at` | `DATETIME(6)` | `NOT NULL` | |
| `ip_address_hash` | `VARCHAR(64)` | `NULL` | Hashed IP |

### 2.4 `uploads_voiceprofile` (**VoiceProfile**)
- **Purpose:** Stores uploaded voice reference file path (`media/voice_references/...`), validated audio properties, ElevenLabs voice conditioning ID (if temporary clone created), and TTL expiration.
- **Relationships:** `N:1` -> `User`, `N:1` -> `Project`, `N:1` -> `VoiceConsentRecord` (`ON DELETE RESTRICT`).

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | |
| `user_id` | `CHAR(36)` | `FK -> accounts_user(id) ON DELETE CASCADE`, `INDEX` | |
| `project_id` | `CHAR(36)` | `FK -> projects_project(id) ON DELETE CASCADE`, `INDEX` | |
| `consent_record_id` | `CHAR(36)` | `FK -> consent_voiceconsentrecord(id) ON DELETE RESTRICT` | Required consent |
| `audio_file` | `VARCHAR(255)` | `UNIQUE`, `NOT NULL` | Django `FileField` relative path under `media/voice_references/<user_id>/<project_id>/` |
| `normalized_relative_path` | `VARCHAR(512)` | `NULL` | Clean PCM WAV relative path |
| `provider_voice_id` | `VARCHAR(255)` | `NULL` | ElevenLabs temporary voice ID (deleted on purge) |
| `mime_type` | `VARCHAR(64)` | `NOT NULL` | Verified via magic bytes & `ffprobe` |
| `file_size_bytes` | `BIGINT UNSIGNED` | `NOT NULL` | Enforced <= `MAX_REFERENCE_AUDIO_MB` |
| `duration_seconds` | `DECIMAL(8,2)` | `NOT NULL` | Enforced <= `MAX_REFERENCE_AUDIO_SECONDS` |
| `sha256_checksum` | `CHAR(64)` | `NOT NULL` | |
| `expires_at` | `DATETIME(6)` | `NOT NULL`, `INDEX` | Retention purge timestamp |
| `deleted_at` | `DATETIME(6)` | `NULL` | Set when file & provider cache deleted |
| `created_at` | `DATETIME(6)` | `NOT NULL` | |

### 2.5 `content_slide` (**Slide**)
- **Purpose:** Stores structured, versioned slides generated from the topic and Tavily research sources. Version history is preserved via `draft_version`.
- **Relationships:** `N:1` -> `Project`; `1:1` -> `Narration`.

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | |
| `project_id` | `CHAR(36)` | `FK -> projects_project(id) ON DELETE CASCADE`, `INDEX` | |
| `draft_version` | `INT UNSIGNED` | `NOT NULL`, DEFAULT `1` | Version history preserved per edit |
| `slide_order` | `SMALLINT UNSIGNED` | `NOT NULL` | `UNIQUE (project_id, draft_version, slide_order)` |
| `slide_key` | `VARCHAR(32)` | `NOT NULL` | e.g., `'s01'` |
| `layout` | `VARCHAR(32)` | `NOT NULL`, DEFAULT `'bullets'` | `title`, `objectives`, `bullets`, `comparison`, `process`, `chart`, `summary`, `references` |
| `title` | `VARCHAR(255)` | `NOT NULL` | Slide title |
| `key_points_json` | `JSON` | `NOT NULL` | Concise bullet strings |
| `explanation` | `TEXT` | `NOT NULL` | Educational explanation |
| `visual_brief` | `TEXT` | `NOT NULL` | Visual layout/diagram guidance |
| `source_keys_json` | `JSON` | `NOT NULL` | Cited `ResearchSource.source_key`s |
| `created_at` / `updated_at` | `DATETIME(6)` | `NOT NULL` | |

### 2.6 `content_narration` (**Narration**)
- **Purpose:** Stores per-slide narration script text, approval lock, pacing estimate, and path to synthesized audio under `media/generated_audio/`.
- **Relationships:** `1:1` -> `Slide`, `N:1` -> `Project`, `N:1` -> `VoiceProfile` (`ON DELETE SET NULL`).

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | |
| `project_id` | `CHAR(36)` | `FK -> projects_project(id) ON DELETE CASCADE`, `INDEX` | |
| `slide_id` | `CHAR(36)` | `FK -> content_slide(id) ON DELETE CASCADE`, `UNIQUE` | One narration per slide version |
| `voice_profile_id` | `CHAR(36)` | `FK -> uploads_voiceprofile(id) ON DELETE SET NULL`, `NULL` | Authorized voice used |
| `narration_text` | `TEXT` | `NOT NULL` | Editable script text |
| `estimated_duration_seconds` | `DECIMAL(7,2)` | `NOT NULL`, DEFAULT `0` | Word-count estimate |
| `actual_audio_duration_seconds` | `DECIMAL(7,2)` | `NULL` | Measured via `ffprobe` |
| `audio_relative_path` | `VARCHAR(512)` | `NULL` | Under `media/generated_audio/<user_id>/<project_id>/` |
| `is_approved` | `TINYINT(1)` | `NOT NULL`, DEFAULT `0` | Locked before TTS |
| `updated_at` | `DATETIME(6)` | `NOT NULL` | |

### 2.7 `content_researchsource` (**ResearchSource**)
- **Purpose:** Stores traceable Tavily search results (titles, URLs, publishers, snippets/claim links) per project draft version.
- **Relationships:** `N:1` -> `Project`.

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | |
| `project_id` | `CHAR(36)` | `FK -> projects_project(id) ON DELETE CASCADE`, `INDEX` | |
| `draft_version` | `INT UNSIGNED` | `NOT NULL`, DEFAULT `1` | `UNIQUE (project_id, draft_version, source_key)` |
| `source_key` | `VARCHAR(32)` | `NOT NULL` | e.g., `'src_01'` |
| `title` | `VARCHAR(500)` | `NOT NULL` | |
| `url` | `TEXT` | `NOT NULL` | Verified HTTP(S) URL |
| `publisher` | `VARCHAR(255)` | `NOT NULL`, DEFAULT `''` | |
| `snippet` | `TEXT` | `NOT NULL`, DEFAULT `''` | Retrieved excerpt metadata |
| `accessed_at` | `DATETIME(6)` | `NOT NULL` | |
| `supports_claim_ids_json` | `JSON` | `NOT NULL` | Traceable claim IDs |

### 2.8 `jobs_generationjob` (**GenerationJob**)
- **Purpose:** Tracks asynchronous job states (`QUEUED` -> `COMPLETED`/`FAILED`/`CANCELLED`), `draft_version`, idempotency keys, and safe error details.
- **Relationships:** `N:1` -> `Project`.

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | |
| `project_id` | `CHAR(36)` | `FK -> projects_project(id) ON DELETE CASCADE`, `INDEX` | |
| `draft_version` | `INT UNSIGNED` | `NULL` | Target draft version |
| `task_type` | `VARCHAR(32)` | `NOT NULL` | `CONTENT_GENERATION`, `VOICE_PREVIEW`, `FINAL_OUTPUT` |
| `state` | `VARCHAR(32)` | `NOT NULL`, `INDEX` | State machine status |
| `progress_stage` | `VARCHAR(64)` | `NOT NULL`, DEFAULT `''` | Human-safe stage label |
| `worker_task_id` | `VARCHAR(255)` | `NULL`, `INDEX` | Background runner task ID |
| `idempotency_key` | `VARCHAR(128)` | `UNIQUE`, `NULL` | Duplicate execution guard |
| `retry_count` | `INT UNSIGNED` | `NOT NULL`, DEFAULT `0` | |
| `error_code` / `error_message` | `VARCHAR` | `NULL` | Safe error metadata |
| `started_at` / `finished_at` / `created_at` | `DATETIME(6)` | | Timestamps |

### 2.9 `storage_renderedfile` (**RenderedFile**)
- **Purpose:** Tracks generated files under `media/generated_audio/`, `media/presentations/`, and `media/videos/` with checksums and owner-scoped private download access.
- **Relationships:** `N:1` -> `Project`, `N:1` -> `GenerationJob` (`ON DELETE SET NULL`).

| Column | MySQL Type | Constraints & Indexes | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `CHAR(36)` | `PRIMARY KEY` | |
| `project_id` | `CHAR(36)` | `FK -> projects_project(id) ON DELETE CASCADE`, `INDEX` | |
| `generation_job_id` | `CHAR(36)` | `FK -> jobs_generationjob(id) ON DELETE SET NULL`, `NULL` | |
| `file_type` | `VARCHAR(32)` | `NOT NULL` | `VOICE_PREVIEW`, `SLIDE_AUDIO`, `PPTX`, `AUDIO_BUNDLE_ZIP`, `MP4`, `SRT`, `THUMBNAIL` |
| `slide_key` | `VARCHAR(32)` | `NULL` | For slide-level audio/thumbnails |
| `file` | `VARCHAR(255)` | `UNIQUE`, `NOT NULL` | Django `FileField` relative path inside `media/` |
| `mime_type` | `VARCHAR(128)` | `NOT NULL` | |
| `file_size_bytes` | `BIGINT UNSIGNED` | `NOT NULL` | |
| `duration_seconds` | `DECIMAL(8,2)` | `NULL` | |
| `sha256_checksum` | `CHAR(64)` | `NOT NULL` | |
| `deleted_at` | `DATETIME(6)` | `NULL` | |
| `created_at` | `DATETIME(6)` | `NOT NULL` | |
