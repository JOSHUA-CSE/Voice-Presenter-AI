# VoicePresenter AI — Hugging Face ZeroGPU F5-TTS Integration Guide

## 1. Architecture Overview

VoicePresenter AI integrates F5-TTS via a backend-only Django service using `gradio_client`:

```text
React + Vite (:5173)
   |  Session Cookie + CSRF (never contacts Hugging Face directly)
   v
Django + DRF (:8000)
   |-- Enforces user authentication, VoiceProfile ownership, VoiceConsentRecord, and approved script gate
   |-- Enforces per-user throttling (voice_synthesis: 30/hour) & bounded concurrency
   |-- backend/voice/huggingface_f5_service.py (gradio_client + handle_file + per-request temp dir)
   v
Hugging Face ZeroGPU Space: JOSHUACSE/voice-cloner-f5-tts (/generate)
```

Key invariants:
- React communicates **only** with Django (`/api/*`); `HF_TOKEN` and Space internals are never exposed to browser code.
- Every generation request independently reads the current user's selected private `VoiceProfile` audio and matching `reference_text`, stages it in an isolated per-request temporary directory, calls `/generate`, validates the returned WAV, and cleans up temporary files immediately.
- No automatic speech recognition (ASR) or transcription is ever performed on uploaded voice recordings.

---

## 2. Gradio API Contract (`JOSHUACSE/voice-cloner-f5-tts`)

Implemented in [`backend/voice/huggingface_f5_service.py`](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/backend/voice/huggingface_f5_service.py) and wrapped by [`backend/voice/tts_adapter.py`](file:///c:/Users/Joshua%20Rubert%20R/Projects/VoicePresenter-AI/backend/voice/tts_adapter.py):

- **Space ID:** `JOSHUACSE/voice-cloner-f5-tts` (`HF_F5_SPACE_ID`)
- **API Name:** `/generate` (`HF_F5_API_NAME`)
- **Parameters:**
  1. `reference_audio`: `handle_file(staged_audio_path)`
  2. `reference_text`: User-provided transcript matching the uploaded recording
  3. `target_text`: Approved slide narration text to synthesize
- **Response:** Filepath to generated WAV audio, validated for `RIFF`/`WAVE` headers and readable PCM frames (`wave.open`) before saving to private storage (`media/generated_audio/`).

---

## 3. Environment Variables (`backend/.env`)

Configure these backend-only variables in `backend/.env` (never in `VITE_*` variables):

```dotenv
HF_F5_ENABLED=true
HF_F5_SPACE_ID=JOSHUACSE/voice-cloner-f5-tts
HF_F5_API_NAME=/generate
HF_F5_TIMEOUT_SECONDS=180
HF_F5_MAX_CONCURRENCY=2
HF_TOKEN=
```

- `.env` is excluded by `.gitignore`.
- `.env.example` contains safe defaults/placeholders only.

---

## 4. Security Evaluation: Public Space vs. Private Space with `HF_TOKEN`

- **Current Prototype State:** `JOSHUACSE/voice-cloner-f5-tts` is **public**.
- **Risk of Keeping the Space Public:**
  1. Anyone who discovers `JOSHUACSE/voice-cloner-f5-tts` can call its Gradio UI or `/generate` endpoint directly, bypassing Django's authentication, consent, and rate limits, and consuming your Space's ZeroGPU quota.
  2. Anonymous unauthenticated ZeroGPU calls from Django without `HF_TOKEN` also hit strict per-IP ZeroGPU quotas (~180s/day observed during live testing: `180s requested vs. 177s left`).
- **Recommended Production / Pre-Demo Hardening:**
  1. Add a server-side Hugging Face access token (`HF_TOKEN=hf_...`) in `backend/.env` (never committed, never sent to React) so Django authenticates requests to Hugging Face and gains higher ZeroGPU quota.
  2. Make the Hugging Face Space **Private** in Space Settings once `HF_TOKEN` is set in `backend/.env`—`huggingface_f5_service.py` already passes `hf_token=settings.HF_TOKEN or None` to `Client(...)`, so switching from public to private requires zero code changes.

---

## 5. Starting Local Django & React (Windows PowerShell)

### Backend (Django)
```powershell
.\.venv\Scripts\Activate.ps1
cd backend
python manage.py migrate
python manage.py runserver 8000
```

### Frontend (React + Vite)
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:5173`.

---

## 6. Troubleshooting

| Error Code | Cause | Resolution |
| :--- | :--- | :--- |
| `TTS_QUOTA_EXCEEDED` (`429`) | Hugging Face ZeroGPU daily quota exceeded | Set a valid `HF_TOKEN` in `backend/.env` or wait for ZeroGPU quota reset. |
| `TTS_GPU_UNAVAILABLE` (`503`) | ZeroGPU queue full or GPU allocation failed | Retry shortly; reduce `HF_F5_MAX_CONCURRENCY` if needed. |
| `TTS_SPACE_UNAVAILABLE` (`503`) | Space is sleeping, building, or unreachable | Open the Space page to wake it up and check Space status. |
| `TTS_AUTH_ERROR` (`502`) | Private Space rejected missing/invalid `HF_TOKEN` | Verify `HF_TOKEN` in `backend/.env` and restart Django. |
| `TTS_TIMEOUT` (`504`) | Generation exceeded `HF_F5_TIMEOUT_SECONDS` | Increase `HF_F5_TIMEOUT_SECONDS` or keep slide narrations concise. |
| `MISSING_REFERENCE_TEXT` (`400`) | Reference transcript is empty | Enter and save the transcript matching your uploaded voice recording. |
| `TTS_INVALID_AUDIO` (`502`) | Returned file was missing, empty, or not valid WAV | Check Space logs on Hugging Face for synthesis errors. |
