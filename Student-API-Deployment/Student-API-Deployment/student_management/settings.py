"""Lesson 19. Local Python uses SQLite. Containers use PostgreSQL."""
from datetime import timedelta
import os
from pathlib import Path
import re

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
APP_ENV = os.environ.get("APP_ENV", "local")
if APP_ENV not in {"local", "compose", "production"}:
    raise ImproperlyConfigured("APP_ENV must be local, compose, or production.")
if APP_ENV == "local":
    load_dotenv(BASE_DIR / ".env")  # Does not overwrite exported variables.


def required(name):
    value = os.environ.get(name)
    if not value:
        raise ImproperlyConfigured(f"Missing {name}. Check the environment or run setup_env.py locally.")
    return value


PRODUCTION = APP_ENV == "production"
DEBUG = APP_ENV == "local"
SECRET_KEY = required("DJANGO_SECRET_KEY")
JWT_SIGNING_KEY = required("JWT_SIGNING_KEY")
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]

if PRODUCTION:
    if len(SECRET_KEY) < 50 or len(JWT_SIGNING_KEY) < 50 or SECRET_KEY == JWT_SIGNING_KEY:
        raise ImproperlyConfigured("Use two independent long random secrets.")
    host = required("SITE_HOST")
    if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}", host):
        raise ImproperlyConfigured("SITE_HOST must be a DNS name only.")
    ALLOWED_HOSTS = [host]
    CSRF_TRUSTED_ORIGINS = [f"https://{host}"]
    # Only the loopback-bound reverse proxy may reach the app. It replaces this header.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 300  # Increase after HTTPS and automatic renewals are proven.
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"

if APP_ENV == "local":
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }}
else:
    options = {"connect_timeout": 5}
    if PRODUCTION:
        root_cert = Path(required("DB_SSLROOTCERT"))
        if not root_cert.is_file():
            raise ImproperlyConfigured("The RDS CA bundle must be mounted at DB_SSLROOTCERT.")
        options.update(sslmode="verify-full", sslrootcert=str(root_cert))
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": required("DB_NAME"),
        "USER": required("DB_USER"),
        "PASSWORD": required("DB_PASSWORD"),
        "HOST": required("DB_HOST"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "OPTIONS": options,
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }}

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
if not DEBUG:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        },
    }

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'students.middleware.api_request_logging',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

# Local runserver already handles static files. WhiteNoise serves built files in containers.
if not DEBUG:
    MIDDLEWARE.insert(2, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = 'student_management.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'student_management.wsgi.application'


# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.0/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True



INSTALLED_APPS.extend(["rest_framework", "students"])

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Topic 15. Use an independent secret from the environment.

INSTALLED_APPS.append("rest_framework_simplejwt.token_blacklist")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
}

SIMPLE_JWT = {
    "SIGNING_KEY": JWT_SIGNING_KEY,
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

if PRODUCTION:
    # Disable the browsable API and Basic Auth on the public deployment.
    REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = ["rest_framework.renderers.JSONRenderer"]
    REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] = [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{levelname} {name} {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "loggers": {
        "django": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "students.api": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
