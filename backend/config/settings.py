import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BASE_DIR / ".env", override=True)


def _env_list(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


DEBUG = (os.getenv("DJANGO_DEBUG") or "true").lower() in {"1", "true", "yes"}
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY") or (
    "dev-only-insecure-secret-key-change-me" if DEBUG else ""
)
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "corsheaders",
    "rest_framework",
    # VoicePresenter AI modular apps
    "accounts",
    "projects",
    "consent",
    "uploads",
    "content",
    "voice",
    "rendering",
    "jobs",
    "storage",
    "audit",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Primary database: MySQL 8 with InnoDB storage engine
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": os.getenv("MYSQL_DATABASE", "voicepresenter_ai"),
        "USER": os.getenv("MYSQL_USER", "vp_user"),
        "PASSWORD": os.getenv("MYSQL_PASSWORD", ""),
        "HOST": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "PORT": os.getenv("MYSQL_PORT", "3306"),
        "OPTIONS": {
            "charset": "utf8mb4",
            "init_command": (
                "SET default_storage_engine=INNODB, "
                "sql_mode='STRICT_TRANS_TABLES'"
            ),
        },
    }
}

# Local private media storage for prototype (never exposed via public URLs)
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(PROJECT_ROOT / "media"))).resolve()
BACKGROUND_EXECUTION_MODE = os.getenv("BACKGROUND_EXECUTION_MODE", "thread")

# Voice upload & media validation limits
MAX_REFERENCE_AUDIO_MB = int(os.getenv("MAX_REFERENCE_AUDIO_MB") or 25)
MAX_REFERENCE_AUDIO_SECONDS = int(os.getenv("MAX_REFERENCE_AUDIO_SECONDS") or 180)
VOICE_REFERENCE_RETENTION_HOURS = int(os.getenv("VOICE_REFERENCE_RETENTION_HOURS") or 24)
FFMPEG_BIN = os.getenv("FFMPEG_BIN") or "ffmpeg"
FFPROBE_BIN = os.getenv("FFPROBE_BIN") or "ffprobe"

# AI Content & Research Providers (Topic-only; never receive voice audio)
LLM_PROVIDER = (os.getenv("LLM_PROVIDER") or "groq").strip().lower()
GROQ_API_KEY = os.getenv("GROQ_API_KEY") or ""
GROQ_MODEL = (os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b").strip()
GROQ_BASE_URL = (os.getenv("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").strip().rstrip("/")
GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS") or 45.0)
GROQ_MAX_RETRIES = int(os.getenv("GROQ_MAX_RETRIES") or 2)
GROQ_VERIFY_MODEL = (os.getenv("GROQ_VERIFY_MODEL") or "true").strip().lower() in {"1", "true", "yes"}
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or ""
GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-2.5-flash"
SEARCH_PROVIDER = os.getenv("SEARCH_PROVIDER") or "tavily"
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY") or ""

# Voice Cloning / Text-to-Speech (Hugging Face ZeroGPU F5-TTS via Django backend only; never exposed to browser)
HF_F5_ENABLED = (os.getenv("HF_F5_ENABLED") or "true").strip().lower() in {"1", "true", "yes"}
HF_F5_SPACE_ID = (os.getenv("HF_F5_SPACE_ID") or "JOSHUACSE/voice-cloner-f5-tts").strip()
HF_F5_API_NAME = (os.getenv("HF_F5_API_NAME") or "/generate").strip() or "/generate"
HF_F5_TIMEOUT_SECONDS = float(os.getenv("HF_F5_TIMEOUT_SECONDS") or 180.0)
HF_F5_MAX_CONCURRENCY = max(1, int(os.getenv("HF_F5_MAX_CONCURRENCY") or 2))
HF_F5_MATCH_INPUT_SPEED = (os.getenv("HF_F5_MATCH_INPUT_SPEED") or "true").strip().lower() in {"1", "true", "yes"}
HF_TOKEN = (os.getenv("HF_TOKEN") or "").strip()
ENABLE_VOICE_SYNTHESIS = (os.getenv("ENABLE_VOICE_SYNTHESIS") or "true").strip().lower() in {"1", "true", "yes"}

AUTH_USER_MODEL = "accounts.User"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# CORS & Cookie Auth / CSRF
CORS_ALLOWED_ORIGINS = _env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = _env_list("CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
if DEBUG:
    for _tunnel_origin in (
        "https://*.trycloudflare.com",
        "https://*.ngrok-free.app",
        "https://*.lhr.life",
        "https://*.loca.lt",
    ):
        if _tunnel_origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_tunnel_origin)

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "EXCEPTION_HANDLER": "config.exceptions.custom_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "120/min",
        "auth": "15/min",
        "voice_upload": "20/hour",
        "voice_synthesis": "30/hour",
        "content_gen": "30/hour",
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}
