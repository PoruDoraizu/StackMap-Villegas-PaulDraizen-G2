"""
Django settings for the STACKMAP project.

Secrets and database credentials are read from a local .env file (never
committed). See .env.example for the variables you need to set.
"""

import os
import sys
from pathlib import Path

import dj_database_url
from django.contrib.messages import constants as message_constants
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from .storage_settings import build_storages

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("SECRET_KEY is not set. Copy .env.example to .env and fill it in.")

DEBUG = env_bool("DEBUG", False)

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Render sets RENDER_EXTERNAL_HOSTNAME (e.g. stackmap.onrender.com) on the deployed service,
# so the deployment domain is allowed and trusted for HTTPS form posts without extra setup.
RENDER_EXTERNAL_HOSTNAME = os.getenv("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")

RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == "test"


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "catalog",
    "microcredentials",
    "equivalency",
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
]

ROOT_URLCONF = "stackmap.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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

WSGI_APPLICATION = "stackmap.wsgi.application"


# Database: PostgreSQL / Supabase, configured through DATABASE_URL in .env.
# Example: postgresql://user:password@host:5432/dbname?sslmode=require

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ImproperlyConfigured(
        "DATABASE_URL is not set. Add your PostgreSQL/Supabase connection string to .env."
    )

DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=600,
        conn_health_checks=True,
    )
}


# Authentication

AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    # Lets users sign in with either their username or their email address.
    "accounts.backends.UsernameOrEmailBackend",
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 hours
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True


# Security headers. HTTPS-only protections are switched on with HTTPS=True in .env
# (leave it False when running locally over http://, or logins will not work).

HTTPS = env_bool("HTTPS", False)
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS
SECURE_SSL_REDIRECT = HTTPS
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30 if HTTPS else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = HTTPS
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if HTTPS else None
# HSTS preload is not used: a *.onrender.com subdomain cannot be submitted to browser preload lists.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Uploads: reject request bodies far larger than the biggest allowed file (5 MB evidence).
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024


# Internationalization

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True


# Static files and uploaded media (profile photos)

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
# Production (COMPRESS_STATIC=True, set on Render): collectstatic copies the files to
# STATIC_ROOT with hashed, compressed names that WhiteNoise serves with long cache headers.
# Development: WhiteNoise serves straight from static/, so DEBUG=False also works locally
# without running collectstatic.
COMPRESS_STATIC = env_bool("COMPRESS_STATIC", False) and not RUNNING_TESTS
WHITENOISE_USE_FINDERS = not COMPRESS_STATIC

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Credential evidence is private: never served directly, only through a view that checks permissions.
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"

# Uploaded files go to Supabase Storage when it is configured in .env, so they survive
# redeploys and are not tied to one server's disk. Without keys, and always while the
# tests run, they stay on the local disk. See stackmap/storage_settings.py.
STORAGES = build_storages(os.environ, PRIVATE_MEDIA_ROOT, running_tests=RUNNING_TESTS)
if COMPRESS_STATIC:
    STORAGES["staticfiles"] = {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}
USE_SUPABASE_STORAGE = STORAGES["evidence"]["BACKEND"] != "django.core.files.storage.FileSystemStorage"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MESSAGE_TAGS = {message_constants.ERROR: "error"}


# Email, used for password reset links. With BREVO_API_KEY set, mail goes through Brevo's HTTP
# API (Render's free plan blocks SMTP ports). Otherwise development prints messages to the
# console and production falls back to SMTP configured through EMAIL_* variables.
# EMAIL_BACKEND overrides the choice.

BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "STACKMAP <no-reply@stackmap.local>")
PASSWORD_RESET_TIMEOUT = 60 * 60  # reset links work for one hour

if BREVO_API_KEY:
    _mail_backend = "stackmap.email_backends.BrevoEmailBackend"
    _mail_options = {"api_key": BREVO_API_KEY}
elif DEBUG:
    _mail_backend, _mail_options = "django.core.mail.backends.console.EmailBackend", {}
else:
    _mail_backend = "django.core.mail.backends.smtp.EmailBackend"
    _mail_options = {
        "host": os.getenv("EMAIL_HOST", "localhost"),
        "port": int(os.getenv("EMAIL_PORT", "587")),
        "username": os.getenv("EMAIL_HOST_USER", ""),
        "password": os.getenv("EMAIL_HOST_PASSWORD", ""),
        "use_tls": env_bool("EMAIL_USE_TLS", True),
    }

MAILERS = {
    "default": {
        "BACKEND": os.getenv("EMAIL_BACKEND", _mail_backend),
        "OPTIONS": _mail_options if "EMAIL_BACKEND" not in os.environ else {},
    },
}


# Logging: with DEBUG=False, unexpected errors show the custom 500 page to the user and the
# full traceback is written to the console instead.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
    },
}
