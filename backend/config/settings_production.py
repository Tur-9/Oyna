import os
import re
from base64 import b64decode
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403
from .settings import HALYK_CHECKOUT_MODE, HALYK_SANDBOX, MAIL_KEY, MAIL_URL, RENDER_HOSTNAME
from .settings import MIDDLEWARE as BASE_MIDDLEWARE
from .settings import SECRET_KEY as BASE_SECRET_KEY


def required_list(name):
    render_default = {
        "DJANGO_ALLOWED_HOSTS": RENDER_HOSTNAME,
        "DJANGO_CSRF_TRUSTED_ORIGINS": f"https://{RENDER_HOSTNAME}" if RENDER_HOSTNAME else "",
    }
    values = [
        value.strip()
        for value in os.environ.get(name, render_default[name]).split(",")
        if value.strip()
    ]
    if not values:
        raise ImproperlyConfigured(f"{name} must be set in production.")
    return values


# Render Blueprints generate 32 random bytes encoded as 44 base64 characters.
if RENDER_HOSTNAME and re.fullmatch(r"[A-Za-z0-9+/]{43}=", BASE_SECRET_KEY):
    SECRET_KEY = b64decode(BASE_SECRET_KEY, validate=True).hex()
else:
    SECRET_KEY = BASE_SECRET_KEY

if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured("Generate a strong production DJANGO_SECRET_KEY of at least 50 characters.")

ALLOWED_HOSTS = required_list("DJANGO_ALLOWED_HOSTS")
if any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host) for host in ALLOWED_HOSTS):
    raise ImproperlyConfigured("Production allowed hosts must be explicit DNS names or IPv4 addresses.")

CSRF_TRUSTED_ORIGINS = required_list("DJANGO_CSRF_TRUSTED_ORIGINS")
for origin in CSRF_TRUSTED_ORIGINS:
    parts = urlsplit(origin)
    if (
        parts.scheme != "https" or parts.hostname not in {host.lower() for host in ALLOWED_HOSTS}
        or parts.username is not None or parts.path or parts.query or parts.fragment
    ):
        raise ImproperlyConfigured("Trusted origins must be HTTPS origins on an allowed host.")

DEBUG = DEV_MODE = DEV_SEED = SHOW_SAMPLE_FACILITIES = MAIL_CONSOLE = False
if HALYK_SANDBOX and HALYK_CHECKOUT_MODE == "WIDGET":
    raise ImproperlyConfigured("Halyk widget testing is available only in isolated development.")
ISOLATED_DEMO = os.environ.get("OYNA_ISOLATED_DEMO") == "1"
# Half a mail setup would quietly create accounts without a code, so refuse to start.
if (MAIL_URL or MAIL_KEY) and not (MAIL_URL.startswith("https://") and len(MAIL_KEY) >= 32):
    raise ImproperlyConfigured(
        "Set OYNA_MAIL_URL (https) and OYNA_MAIL_KEY (at least 32 characters) together, or neither."
    )
MOCK_PAYMENTS = ISOLATED_DEMO and os.environ.get("OYNA_MOCK_PAYMENTS") == "1"
MIDDLEWARE = [*BASE_MIDDLEWARE, "django.middleware.clickjacking.XFrameOptionsMiddleware"]
X_FRAME_OPTIONS = "DENY"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_REFERRER_POLICY = "same-origin"
