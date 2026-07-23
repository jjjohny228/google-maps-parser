"""Django settings for the website-sales platform."""

from pathlib import Path

import environ

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

env = environ.Env(
    DEBUG=(bool, False),
)
environ.Env.read_env(PROJECT_ROOT / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-change-me")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    # Local
    "apps.campaigns",
    "apps.leads",
    "apps.scraping",
    "apps.analysis",
    "apps.generation",
    "apps.outreach",
    "apps.upsell",
    "apps.api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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
        "DIRS": [BACKEND_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://postgres:postgres@localhost:5432/website_sales",
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = env("TIME_ZONE", default="UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BACKEND_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BACKEND_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_REDIRECT_URL = "/"
LOGIN_URL = "/admin/login/"

# --- Celery ---
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/1")
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_TASK_TRACK_STARTED = True

# --- Outreach (email) ---
# Public base URL used to build absolute mockup / unsubscribe links in emails.
PLATFORM_BASE_URL = env("PLATFORM_BASE_URL", default="http://localhost:8000")
# Safety: dry-run forces the console provider so nothing is actually sent. Flip to 0 only
# once Mailgun is configured, the sending domain has SPF/DKIM/DMARC, and you intend to send.
OUTREACH_DRY_RUN = env.bool("OUTREACH_DRY_RUN", default=True)
EMAIL_PROVIDER = env("EMAIL_PROVIDER", default="console")  # console | mailgun
OUTREACH_FROM_NAME = env("OUTREACH_FROM_NAME", default="Alex")
OUTREACH_FROM_EMAIL = env("OUTREACH_FROM_EMAIL", default="hello@example.com")
OUTREACH_PHYSICAL_ADDRESS = env(
    "OUTREACH_PHYSICAL_ADDRESS", default="123 Example St, Berlin, Germany"
)
MAILGUN_API_KEY = env("MAILGUN_API_KEY", default="")
MAILGUN_DOMAIN = env("MAILGUN_DOMAIN", default="")
MAILGUN_API_BASE = env("MAILGUN_API_BASE", default="https://api.mailgun.net/v3")

# --- Outreach (SMS / voice) ---
SMS_PROVIDER = env("SMS_PROVIDER", default="console")  # console | twilio
VOICE_PROVIDER = env("VOICE_PROVIDER", default="console")  # console | livekit
TWILIO_ACCOUNT_SID = env("TWILIO_ACCOUNT_SID", default="")
TWILIO_AUTH_TOKEN = env("TWILIO_AUTH_TOKEN", default="")
TWILIO_FROM_NUMBER = env("TWILIO_FROM_NUMBER", default="")
LIVEKIT_URL = env("LIVEKIT_URL", default="")
LIVEKIT_API_KEY = env("LIVEKIT_API_KEY", default="")
LIVEKIT_API_SECRET = env("LIVEKIT_API_SECRET", default="")

def _int_env(key: str, default: int) -> int:
    """int() a setting, tolerating an inline `# comment` or stray whitespace in the .env."""
    raw = env(key, default=str(default)).split("#", 1)[0].strip()
    try:
        return int(raw)
    except ValueError:
        return default


# --- LLM (OpenAI, via LangChain) ------------------------------------------------------
# The project uses OpenAI only. Every LLM call (art-direction prompt writer, outreach email
# writer, analysis design review) runs through LangChain on this one model. No key => the
# calls no-op (no image / English email template / null design score), so the pipeline and
# tests run offline.
OPENAI_API_KEY = env("OPENAI_API_KEY", default="")
OPENAI_MODEL = env("OPENAI_MODEL", default="gpt-5.4")

# --- Generation image step: kie.ai (https://docs.kie.ai) ------------------------------
# Empty key => no image is rendered (the Mockup stays pending).
KIE_API_KEY = env("KIE_API_KEY", default="")
KIE_BASE_URL = env("KIE_BASE_URL", default="https://api.kie.ai")
KIE_IMAGE_MODEL = env("KIE_IMAGE_MODEL", default="nano-banana-2")
KIE_IMAGE_ASPECT = env("KIE_IMAGE_ASPECT", default="9:16")
KIE_IMAGE_RESOLUTION = env("KIE_IMAGE_RESOLUTION", default="2K")  # 1K|2K|4K
KIE_POLL_TIMEOUT = _int_env("KIE_POLL_TIMEOUT", 300)  # seconds to wait for the render

# Cloudflare R2 (S3-compatible) — the input screenshot is uploaded here so kie.ai can
# fetch it by a public URL (MEDIA_ROOT on localhost is unreachable to a third party).
# Empty keys => upload is skipped and the pipeline falls back to PLATFORM_BASE_URL.
R2_ACCOUNT_ID = env("R2_ACCOUNT_ID", default="")
R2_ACCESS_KEY_ID = env("R2_ACCESS_KEY_ID", default="")
R2_SECRET_ACCESS_KEY = env("R2_SECRET_ACCESS_KEY", default="")
R2_BUCKET = env("R2_BUCKET", default="")
R2_PUBLIC_BASE_URL = env("R2_PUBLIC_BASE_URL", default="")  # e.g. https://pub-xxxx.r2.dev

# --- Analysis: skip already-good sites ------------------------------------------------
# A lead whose existing site passes at least this many heuristic checks (out of 11) AND
# scores at least this on the AI design review is marked `skipped` — not worth pitching a
# rebuild. No design score => never skipped (heuristics alone don't decide).
ANALYSIS_SKIP_SITE_MIN = _int_env("ANALYSIS_SKIP_SITE_MIN", 9)  # out of 11
ANALYSIS_SKIP_DESIGN_MIN = _int_env("ANALYSIS_SKIP_DESIGN_MIN", 70)  # out of 100

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}
