import os
import sys
from urllib.parse import parse_qs, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = False
ISOLATED_DEMO = False
DEV_MODE = os.environ.get("OYNA_DEV_MODE") == "1"
DEV_SEED = os.environ.get("OYNA_DEV_SEED") == "1"
SHOW_SAMPLE_FACILITIES = DEV_MODE and os.environ.get("OYNA_QA_FIXTURES") == "1"
RENDER_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.postgres",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "rest_framework",
    "apps.accounts",
    "apps.facilities",
    "apps.bookings",
    "apps.matches",
    "apps.community",
    "apps.pricing",
    "apps.splits",
    "apps.operations",
    "apps.tournaments",
    "apps.payments",
    "apps.verification",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "oyna"),
        "USER": os.environ.get("POSTGRES_USER", "oyna"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    },
}
if database_url := os.environ.get("DATABASE_URL"):
    parts = urlsplit(database_url)
    if parts.scheme not in {"postgres", "postgresql"} or not parts.hostname or not parts.path[1:]:
        raise ImproperlyConfigured("DATABASE_URL must be a PostgreSQL connection string.")
    parameters = parse_qs(parts.query)
    sslmode = parameters.get("sslmode", ["require"])[-1]
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise ImproperlyConfigured("DATABASE_URL must require TLS.")
    # Neon supports SCRAM channel binding even when sslmode only requires encryption.
    channel_binding = (
        "require"
        if parts.hostname.endswith(".neon.tech")
        else parameters.get("channel_binding", ["prefer"])[-1]
    )
    if channel_binding not in {"disable", "prefer", "require"}:
        raise ImproperlyConfigured("DATABASE_URL has an invalid channel_binding option.")
    DATABASES["default"].update(
        NAME=unquote(parts.path[1:]),
        USER=unquote(parts.username or ""),
        PASSWORD=unquote(parts.password or ""),
        HOST=parts.hostname,
        PORT=parts.port or 5432,
        OPTIONS={
            "sslmode": sslmode,
            "channel_binding": channel_binding,
            "connect_timeout": 10,
        },
        DISABLE_SERVER_SIDE_CURSORS=True,
    )
elif not DATABASES["default"]["PASSWORD"]:
    raise ImproperlyConfigured("Set POSTGRES_PASSWORD or DATABASE_URL.")
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ["email", "display_name"]},
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEV_MODE
SESSION_COOKIE_HTTPONLY = CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 12 * 60 * 60
CSRF_FAILURE_VIEW = "config.errors.csrf_failure"
DATA_UPLOAD_MAX_MEMORY_SIZE = 32 * 1024
# Encrypts verification documents. Changing it (or SECRET_KEY when unset) makes them unreadable.
DOCUMENT_KEY = os.environ.get("OYNA_DOCUMENT_KEY", "")
TIME_ZONE = "Asia/Almaty"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.security.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "config.errors.api_exception_handler",
}

MOCK_PAYMENTS = os.environ.get("OYNA_MOCK_PAYMENTS") == "1"
# Open testing mode: any account can book with a simulated payment. No money moves and no
# venue operator confirms anything.
DEMO_BOOKING = os.environ.get("OYNA_DEMO_BOOKING") == "1"
# Labeled made-up reviews on the demo site. Set to 0 to remove them at the next start.
DEMO_REVIEWS = os.environ.get("OYNA_DEMO_REVIEWS", "1") == "1"
# Creates the accounts that run directory venues. Empty means none are created.
MANAGER_PASSWORD = os.environ.get("OYNA_MANAGER_PASSWORD", "")
DEMO_HOURLY_PRICE_KZT = 10000
DEMO_HOLD_MINUTES = 10
BOOKING_HORIZON_DAYS = 60
# Six digit codes for registration and password reset. See deployment/mail_script.gs.
# With neither set, accounts are created at once and passwords cannot be reset by email.
MAIL_URL = os.environ.get("OYNA_MAIL_URL", "").strip()
MAIL_KEY = os.environ.get("OYNA_MAIL_KEY", "").strip()
# Development only: codes are written to the server log instead of being sent.
# The test suite registers accounts directly, so a developer's .env must not change that.
MAIL_CONSOLE = DEV_MODE and os.environ.get("OYNA_MAIL_CONSOLE") == "1" and sys.argv[1:2] != ["test"]
HALYK_SANDBOX = os.environ.get("OYNA_HALYK_SANDBOX") == "1"
HALYK_CHECKOUT_MODE = os.environ.get("OYNA_HALYK_CHECKOUT_MODE", "INVOICE")
HALYK_CLIENT_ID = os.environ.get("HALYK_CLIENT_ID", "")
HALYK_CLIENT_SECRET = os.environ.get("HALYK_CLIENT_SECRET", "")
HALYK_SHOP_ID = os.environ.get("HALYK_SHOP_ID", "")
HALYK_TERMINAL_ID = os.environ.get("HALYK_TERMINAL_ID", "")
HALYK_WIDGET_CLIENT_ID = os.environ.get("HALYK_WIDGET_CLIENT_ID", "")
HALYK_WIDGET_CLIENT_SECRET = os.environ.get("HALYK_WIDGET_CLIENT_SECRET", "")
HALYK_WIDGET_TERMINAL_ID = os.environ.get("HALYK_WIDGET_TERMINAL_ID", "")
PAYMENT_RETURN_ORIGIN = os.environ.get("OYNA_PAYMENT_RETURN_ORIGIN", "")
if HALYK_SANDBOX:
    if HALYK_CHECKOUT_MODE == "WIDGET":
        if not DEV_MODE or RENDER_HOSTNAME:
            raise ImproperlyConfigured("The Halyk sandbox widget is available only in isolated development.")
        if not all((HALYK_WIDGET_CLIENT_ID, HALYK_WIDGET_CLIENT_SECRET, HALYK_WIDGET_TERMINAL_ID, PAYMENT_RETURN_ORIGIN)):
            raise ImproperlyConfigured("Set the Halyk retail sandbox client, terminal and return origin.")
    elif HALYK_CHECKOUT_MODE != "INVOICE" or not all((
        HALYK_CLIENT_ID, HALYK_CLIENT_SECRET, HALYK_SHOP_ID, HALYK_TERMINAL_ID, PAYMENT_RETURN_ORIGIN,
    )):
        raise ImproperlyConfigured("Halyk invoice sandbox requires client, shop, terminal and return origin.")

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "catalog": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
}
render_redis_url = os.environ.get("RENDER_REDIS_URL", "")
if cache_url := os.environ.get("OYNA_CACHE_URL") or render_redis_url:
    CACHES["catalog"] = {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": cache_url,
        "KEY_PREFIX": "oyna",
        "OPTIONS": {"socket_connect_timeout": 0.2, "socket_timeout": 0.2},
    }

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL") or render_redis_url or "memory://"
CELERY_TIMEZONE = TIME_ZONE
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BROKER_CONNECTION_TIMEOUT = 5
CELERY_BROKER_TRANSPORT_OPTIONS = {"socket_connect_timeout": 5, "socket_timeout": 5}
CELERY_BEAT_SCHEDULE = {
    "release-expired-matches": {
        "task": "apps.operations.tasks.release_expired_matches",
        "schedule": 10.0,
        "options": {"expires": 20},
    },
    "release-expired-holds": {
        "task": "apps.operations.tasks.release_expired_holds",
        "schedule": 15.0,
        "options": {"expires": 30},
    },
    "generate-schedules": {
        "task": "apps.operations.tasks.generate_schedules",
        "schedule": 3600.0,
        "options": {"expires": 600},
    },
    "reservation-maintenance": {
        "task": "apps.operations.tasks.reservation_maintenance",
        "schedule": 60.0,
        "options": {"expires": 120},
    },
}
if HALYK_SANDBOX:
    CELERY_BEAT_SCHEDULE["halyk-booking-payments"] = {
        "task": "apps.payments.tasks.reconcile_sandbox_payments",
        "schedule": 45.0,
        "options": {"expires": 90},
    }
