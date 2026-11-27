import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
KEY_DIR = Path(os.getenv("KEY_DIR", BASE_DIR / ".runtime/keys"))
if os.getenv("CLINICAL_KEY"):
    # Serverless hosting (Vercel) has no persistent disk: build the key files from environment variables.
    import base64
    import tempfile

    KEY_DIR = Path(tempfile.gettempdir()) / "patient-tracker-keys"
    KEY_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    for _name, _value in {
        "session": os.environ["SESSION_KEY"].encode(),
        "clinical": os.environ["CLINICAL_KEY"].encode(),
        "push.pem": base64.b64decode(os.environ["VAPID_PRIVATE_PEM_B64"]),
        "push.public": os.environ["VAPID_PUBLIC_KEY"].encode(),
    }.items():
        (KEY_DIR / _name).write_bytes(_value)
SECRET_KEY = (KEY_DIR / "session").read_text().strip()
CLINICAL_KEY = (KEY_DIR / "clinical").read_bytes().strip()
TIME_ZONE = os.getenv("CLINIC_TIME_ZONE", "Asia/Karachi")
USE_TZ = True
DEMO_MODE = os.getenv("DEMO_MODE", "0") == "1"
DEBUG = False
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
ROOT_URLCONF = "tracker.urls"
WSGI_APPLICATION = "tracker.wsgi.application"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "clinic",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "clinic.access.PrivatePages",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "clinic.access.shell",
            ]
        },
    }
]
AUTH_USER_MODEL = "clinic.Account"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
if os.getenv("PGHOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": os.environ["PGHOST"],
            "PORT": os.getenv("PGPORT", "5432"),
            "NAME": os.getenv("PGDATABASE", "patient_tracker_demo"),
            "USER": os.getenv("PGUSER", "tracker"),
            "PASSWORD": Path(os.environ["PG_PASSWORD_FILE"]).read_text().strip()
            if os.getenv("PG_PASSWORD_FILE")
            else os.getenv("PGPASSWORD", ""),
            "CONN_MAX_AGE": 0,
            "DISABLE_SERVER_SIDE_CURSORS": True,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.getenv("SQLITE_PATH", BASE_DIR / ".runtime/patient_tracker_demo.sqlite3"),
            "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 20},
        }
    }
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "1025"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "0") == "1"
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "Patient Tracker <clinic@tracker.example>")
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
WHITENOISE_USE_FINDERS = True
if os.getenv("HTTPS_ONLY", "0") == "1":
    # Behind a trusted HTTPS proxy (Vercel) the app sees plain HTTP plus this header.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = [o for o in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if o]
CRON_SECRET = os.getenv("CRON_SECRET", "")
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = (
    os.getenv("HTTPS_ONLY", "0") == "1"
)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
FILE_UPLOAD_MAX_MEMORY_SIZE = 10_500_000
FILE_UPLOAD_HANDLERS = ["clinic.files.BoundedMemoryUpload"]
DATA_UPLOAD_MAX_MEMORY_SIZE = 11_000_000
VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "mailto:clinic@example.org")
LOGIN_URL = "/login"
