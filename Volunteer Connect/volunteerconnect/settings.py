
"""
Django settings for VolunteerConnect - Live Shift Planner.

Configured for local SQLite concurrency, environment-driven secrets,
and role-based campus symposium volunteer operations.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Security settings
DEBUG = os.getenv("DJANGO_DEBUG", "False").lower() in (
    "1", "true", "yes"
)

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "dev-only-volunteerconnect-symposium-local-key-change-in-env",
)

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    "volunteer-connect-live-shift-planner.onrender.com",
]

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG

CSRF_TRUSTED_ORIGINS = [
    "https://volunteer-connect-live-shift-planner.onrender.com",
]

# Installed applications
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "accounts",
    "events",
    "shifts",
]

# Middleware
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",

    # WhiteNoise for Render static files
    "whitenoise.middleware.WhiteNoiseMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Static files configuration
STATIC_URL = "/static/"

STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

# URL configuration
ROOT_URLCONF = "volunteerconnect.urls"

# Templates configuration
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
                "volunteerconnect.context_processors.portal_context",
            ],
        },
    },
]

# WSGI application
WSGI_APPLICATION = "volunteerconnect.wsgi.application"

# Database configuration
DATABASE_NAME = os.getenv("DATABASE_NAME", "db.sqlite3")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / DATABASE_NAME,
        "OPTIONS": {
            "timeout": 20,
        },
    }
}

# Custom user model
AUTH_USER_MODEL = "accounts.User"

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"
    },
]

# Language and timezone
LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Kolkata"

USE_I18N = True

USE_TZ = True

# Default primary key
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Authentication redirects
LOGIN_URL = "accounts:login"

LOGIN_REDIRECT_URL = "events:dashboard"

LOGOUT_REDIRECT_URL = "accounts:login"

# Session and browser security
SESSION_COOKIE_HTTPONLY = True

CSRF_COOKIE_HTTPONLY = True

X_FRAME_OPTIONS = "DENY"

# Live dashboard configuration
LIVE_POLL_INTERVAL_MS = int(
    os.getenv("LIVE_POLL_INTERVAL_MS", "3000")
)

STALE_THRESHOLD_MS = int(
    os.getenv("STALE_THRESHOLD_MS", "10000")
)
