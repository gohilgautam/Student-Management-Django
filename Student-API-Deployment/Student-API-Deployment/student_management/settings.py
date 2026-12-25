import os
from pathlib import Path
from datetime import timedelta

from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

ON_VERCEL = os.getenv("VERCEL") == "1" or os.getenv("VERCEL_CONTAINER") == "1"
if not ON_VERCEL and os.getenv("APP_ENV") != "production":
    load_dotenv(BASE_DIR / ".env")


def required_env(name):
    value = os.getenv(name)
    if not value or not value.strip():
        raise ImproperlyConfigured(f"{name} is required")
    return value


PRODUCTION = ON_VERCEL or os.getenv("APP_ENV") == "production"
SECRET_KEY = required_env("DJANGO_SECRET_KEY")
DEBUG = not PRODUCTION
ALLOWED_HOSTS = []

if PRODUCTION:
    ALLOWED_HOSTS = [
        host.strip() for host in os.getenv("ALLOWED_HOSTS", "").split(",") if host.strip()
    ]
    if ON_VERCEL:
        for name in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL"):
            host = os.getenv(name)
            if host and host not in ALLOWED_HOSTS:
                ALLOWED_HOSTS.append(host)
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    else:
        ALLOWED_HOSTS = ALLOWED_HOSTS or [required_env("SITE_HOST")]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True


APPEND_SLASH = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "console": {
            "format": "{asctime} {levelname} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "console",
        },
    },
    "loggers": {
        "students": {
            "handlers": ["console"],
            "level": os.getenv("LOG_LEVEL", "INFO").upper(),
            "propagate": False,
        },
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

    "rest_framework_simplejwt.token_blacklist",
    'rest_framework',
    'students.apps.StudentsConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'students.middleware.api_request_logging',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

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

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "NUM_PROXIES": 0,
    "DEFAULT_THROTTLE_RATES": {
        "login": "5/minute",
        "register": "5/minute",
        "verify": "5/minute",
        "refresh": "5/minute",
        "logout": "5/minute",
        "change-password": "5/minute",
        "forgot-password": "5/minute",
        "reset-password": "5/minute",
    },
}

SIMPLE_JWT = {
    "SIGNING_KEY": required_env("JWT_SIGNING_KEY"),
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "CHECK_REVOKE_TOKEN": True,
    "UPDATE_LAST_LOGIN": True,
}

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if PRODUCTION or os.getenv("APP_ENV") == "compose"
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        )
    },
}

WSGI_APPLICATION = 'student_management.wsgi.application'

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "admin@example.com"


# Database

if ON_VERCEL or (PRODUCTION and os.getenv("DB_ENGINE") == "mysql"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "HOST": "127.0.0.1",  # Private tunnel inside this instance
            "PORT": "3306",
            "NAME": required_env("DB_NAME"),
            "USER": required_env("DB_USER"),
            "PASSWORD": required_env("DB_PASSWORD"),
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": {
                "charset": "utf8mb4",
                "connect_timeout": 10,
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            },
        }
    }
elif PRODUCTION:
    ssl_mode = os.getenv("DB_SSLMODE") or "verify-full"
    if ssl_mode not in {"require", "verify-full"}:
        raise ImproperlyConfigured("DB_SSLMODE must be require or verify-full.")
    db_options = {"sslmode": ssl_mode}
    if ssl_mode == "verify-full":
        db_options["sslrootcert"] = os.getenv("DB_SSLROOTCERT") or "system"

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": required_env("DB_HOST"),
            "NAME": required_env("DB_NAME"),
            "USER": required_env("DB_USER"),
            "PASSWORD": required_env("DB_PASSWORD"),
            "PORT": os.getenv("DB_PORT") or "5432",
            "OPTIONS": db_options,
        }
    }
else:
    DATABASE_PATH = Path(os.getenv("SQLITE_PATH") or BASE_DIR / "db.sqlite3")
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": DATABASE_PATH,
        }
    }


# Password validation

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


TIME_ZONE = 'UTC'

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
