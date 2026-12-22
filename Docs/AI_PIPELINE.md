# VoicePresenter AI — AI Content & Research Pipeline

> **Golden Rule:** The AI Content Pipeline receives **only** the user-entered topic, language, audience, duration, style, and retrieved trusted research sources. It **never** receives the uploaded voice file, audio metadata, or any transcription.

---

## 1. Content Pipeline Stages (`backend/content/`)

1. **Topic Normalization:**
   - Validate non-empty `topic` (min 3 chars, max 500 chars), `language` (`en` for MVP), `audience`, `target_duration_seconds`, and `output_format`.
   - Reject prompt-injection patterns attempting to override schema constraints or fabricate citations.

2. **Topic Volatility Classification:**
   - Classify whether the topic is *stable/foundational* (e.g., "How Photosynthesis Works") or *current/factual* (e.g., "2026 EU AI Act Compliance", statistics, medical/policy developments).
   - Current/factual topics trigger mandatory web research retrieval before drafting.

3. **Source Retrieval (`research_adapter.py` — Tavily Initial Provider):**
   - Query the provider-independent research service backed initially by **Tavily** (`TAVILY_API_KEY`) for reputable primary sources: official agencies, standards bodies, peer-reviewed papers, and official product documentation.
   - Verify returned URLs are well-formed HTTP(S), persisting `ResearchSource` rows (`source_key`, `title`, `url`, `publisher`, `snippet`, `accessed_at`, `supports_claim_ids_json`) in MySQL 8.
   - **Never send uploaded voice recordings to Tavily or Gemini.**

4. **Outline & Structured Content Drafting (`llm_adapter.py`):**
   - Call Gemini API using **Structured Output / JSON Schema mode** (`response_schema` derived from `shared/schemas/presentation.schema.json`).
   - Persist structured `Slide` (`title`, `key_points_json`, `explanation`, `visual_brief`, `source_keys_json`) and `Narration` (`narration_text`, `estimated_duration_seconds`) records in MySQL 8.
   - Enforce that `narration_text` does not introduce factual claims absent from the slide explanation or retrieved `ResearchSource` records.

5. **Schema & Quality Validation (`validator.py`):**
   - Validate raw LLM JSON using **Pydantic v2**. On failure, retry up to 2 times with schema error feedback; otherwise fail safely.
   - Run deterministic quality checks:
     - **Pacing check:** Estimate spoken duration using `word_count / 140 WPM * 60`; warn if total deviates >25% from `target_duration_seconds`.
     - **Citation check:** Flag any slide containing statistics, dates, or time-sensitive factual claims without an associated `source_key` in `ResearchSource`.
     - **Repetition & structure check:** Ensure logical progression (Title/Intro -> Body -> Summary -> References) and non-empty `narration_text`.

6. **User Review & Approval Gate:**
   - Persist validated `Slide`, `Narration`, and `ResearchSource` rows for `draft_version = 1`.
   - Project enters `AWAITING_USER_REVIEW`.
   - User edits slides/scripts (`PATCH /api/projects/{id}/draft` -> increments `draft_version`) and explicitly approves (`POST /api/projects/{id}/approve-draft`) before any TTS synthesis occurs.

---

## 2. Safeguards Against Hallucinations & Unsafe Advice

- **Source Grounding:** Only `source_ids` actually returned by `research_adapter.py` are allowed in `PresentationDocument.sources[]` (validator rejects hallucinated URLs invented by the LLM).
- **Medical / Legal / Financial Guardrail:** System prompt instructs the LLM to provide educational overviews only and include neutral disclaimers rather than prescriptive medical, legal, or financial advice.
- **Data Integrity for Charts:** `visual_brief` may request a chart only when real numerical data exists in retrieved sources; never fabricate datasets.

---

## 3. Cost & Performance Controls

- **Pre-TTS Estimation:** Total narration word count and estimated TTS cost/duration are computed before the user clicks **Approve & Generate**.
- **Version Caching:** Content drafts are cached per `Project` + `draft_version` + prompt hash, never keyed by voice file.
- **Background Execution:** Research and LLM drafting run asynchronously via the prototype `ThreadPoolExecutor` job runner (upgradable to Celery/Redis later).
