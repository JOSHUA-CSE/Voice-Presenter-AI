# VoicePresenter AI

**AI-Powered Personalized PPTX & Narrated MP4 Video Generation Platform (Local Prototype)**

VoicePresenter AI accepts a user-provided presentation topic, project settings, and an authorized voice reference recording. It independently researches the topic via **Tavily**, generates structured educational slides and narration scripts via **Gemini**, lets the user review and edit the draft, synthesizes voice-matched narration via **ElevenLabs**, and renders either an editable PowerPoint (`.pptx`) with slide-level audio or a synchronized 16:9 `.mp4` explainer video with subtitles.

> **Non-Negotiable Architecture Rule:**  
> The uploaded voice recording is used **exclusively** as a speaker-identity reference for voice conditioning. It is **never** transcribed, analyzed via ASR, summarized, or sent to Gemini or Tavily.

---

## Project Documentation

- [DEVELOPMENT_PLAN.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/DEVELOPMENT_PLAN.md) — Phased prototype implementation roadmap
- [SYSTEM_ARCHITECTURE.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/SYSTEM_ARCHITECTURE.md) — Local MySQL 8 prototype diagram, `media/` layout & upgrade path
- [DATABASE_DESIGN.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/DATABASE_DESIGN.md) — MySQL 8 (InnoDB) 9-table relational schema
- [API_DESIGN.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/API_DESIGN.md) — REST endpoints, session/CSRF security & job state machine
- [AI_PIPELINE.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/AI_PIPELINE.md) — Tavily research, Gemini structured output & fact-checking pipeline
- [VOICE_PROCESSING_RULES.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/VOICE_PROCESSING_RULES.md) — Anti-ASR rules, consent, F5-TTS voice conditioning & deletion policy
- [F5_TTS_INTEGRATION.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/F5_TTS_INTEGRATION.md) — Hugging Face ZeroGPU F5-TTS (`JOSHUACSE/voice-cloner-f5-tts`) `gradio_client` setup, env vars, security & troubleshooting
- [TESTING_CHECKLIST.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/TESTING_CHECKLIST.md) — Critical specification & QA acceptance matrix
- [DEVELOPMENT_LOG.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/DEVELOPMENT_LOG.md) — Phase-by-phase progress & verification log
- [Master Specification](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/VoicePresenter_AI_Complete_Project_Specification.docx) — Original project specification

---

## Prototype Technology Stack

- **Frontend:** React + JavaScript (`.jsx`) + Vite + Tailwind CSS + React Router + Axios + Lucide Icons
- **Backend API:** Python 3.12 + Django + Django REST Framework
- **Database:** MySQL 8.0+ (InnoDB storage engine, `utf8mb4`, `mysqlclient` driver)
- **Background Jobs (Prototype):** Python `ThreadPoolExecutor` + MySQL `GenerationJob` polling (Celery + Redis optional later)
- **Content & Research:** Gemini API (Structured Output) + **Tavily** Search API behind provider-independent adapters
- **Voice / TTS:** **ElevenLabs** behind a provider-independent `TTSProviderAdapter`
- **PPTX & Video Rendering:** `python-pptx` and Python + `FFmpeg`
- **Private Local Storage:** `media/` directory (`voice_references/`, `generated_audio/`, `presentations/`, `videos/`, `temporary/`) organized by `user_id/project_id` behind a modular `StorageBackend` (future R2/S3 upgrade)

---

## Local Setup Instructions (Windows)

### 1. Local Prerequisites
1. **Node.js LTS** (`node`, `npm`)
2. **Python 3.12** (`py` / `python`)
3. **MySQL 8 Server** (`MySQL80` service running locally on port `3306`)
4. **FFmpeg & FFprobe** (required for Phase 3 audio inspection & Phase 8 video rendering)

### 2. MySQL Workbench / SQL Setup
Open MySQL Workbench (connected as `root`) and run:
```sql
CREATE DATABASE IF NOT EXISTS voicepresenter_ai
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'vp_user'@'localhost' IDENTIFIED BY 'CHANGE_ME_STRONG_LOCAL_PASSWORD';
CREATE USER IF NOT EXISTS 'vp_user'@'127.0.0.1' IDENTIFIED BY 'CHANGE_ME_STRONG_LOCAL_PASSWORD';

GRANT ALL PRIVILEGES ON voicepresenter_ai.* TO 'vp_user'@'localhost';
GRANT ALL PRIVILEGES ON voicepresenter_ai.* TO 'vp_user'@'127.0.0.1';
FLUSH PRIVILEGES;
```

### 3. Configure Local `.env`
Copy `.env.example` to `.env` at the repository root and set:
- `DJANGO_SECRET_KEY` (any strong random local string)
- `MYSQL_DATABASE=voicepresenter_ai`, `MYSQL_USER=vp_user`, `MYSQL_PASSWORD=<your chosen password>`
- `GROQ_API_KEY`, `TAVILY_API_KEY`, `HF_F5_SPACE_ID`, and optional `HF_TOKEN` in `backend/.env` (see [F5_TTS_INTEGRATION.md](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/Docs/F5_TTS_INTEGRATION.md))

### 4. Backend Startup (after Phase 2 model refactor & migration approval)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
cd backend
pip install -r requirements.txt
python manage.py makemigrations
python manage.py migrate
python manage.py runserver 8000
```

### 5. Frontend Startup
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
The React UI runs at `http://localhost:5173` and communicates with Django at `http://localhost:8000/api`.
