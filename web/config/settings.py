import base64
import binascii
import os
import sys
from pathlib import Path

import dj_database_url
from cryptography.fernet import Fernet
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Debug is on only for the local dev server (or DJANGO_DEBUG=1). A real server (gunicorn) runs in production mode.
DEBUG = os.environ.get("DJANGO_DEBUG", "1" if "runserver" in sys.argv else "0") == "1"
DEV_KEY = "dev-only-not-secret"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", DEV_KEY)
if not DEBUG and SECRET_KEY == DEV_KEY and not sys.argv[0].endswith("manage.py"):
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY before serving the site in production.")
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "haggle.hackclub.com,localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "https://haggle.hackclub.com").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.sitemaps",
    "django_cotton",
    "django_tailwind_cli",
    "competitions",
    "rsvp",
]

MIDDLEWARE = [
    "rsvp.middleware.health_check",
    "rsvp.middleware.assume_https",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "rsvp.middleware.visitor_cookies",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_ratelimit.middleware.RatelimitMiddleware",
]

if DEBUG:
    INSTALLED_APPS.append("django_browser_reload")
    MIDDLEWARE.append("django_browser_reload.middleware.BrowserReloadMiddleware")

ROOT_URLCONF = "config.urls"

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
                "rsvp.context_processors.admin",
                "rsvp.context_processors.links",
                "rsvp.context_processors.signed_in",
                "competitions.context_processors.open_week",
            ],
            "builtins": [
                "django.templatetags.static",
                "django.contrib.humanize.templatetags.humanize",
                "competitions.templatetags.ui",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Postgres in production via DATABASE_URL (postgres://user:password@host:5432/name); SQLite when it is unset.
DATABASES = {"default": dj_database_url.config(default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=600)}

# "default" is Django's own default, one per worker. "metrics" holds the admin metrics pages on disk, so the
# container's gunicorn workers share them (rsvp/dashboard.py); tests keep nothing between pages. It lives in the home
# folder of whoever runs the site, not /tmp: the image build runs Django's checks as root, which creates the folder,
# and a root-owned /tmp/haggle-metrics was unreadable for the site's own user (every metrics page 500ed, 2026-11-24).
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "metrics": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"} if "test" in sys.argv else
               {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": Path.home() / ".cache" / "haggle-metrics"},
}

# Request errors (500s) also go to the console, so the host's logs have the traceback; Django alone only emails them.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False}},
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "assets"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # filled by collectstatic, served by WhiteNoise
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# Production: cookies only over HTTPS, HSTS, and trust the host's proxy for HTTPS (it must strip the
# header from outside requests, which hosting platforms do). Set DJANGO_SSL_REDIRECT=1 if the host
# does not already force HTTPS.
if not DEBUG:
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    # __Host- cookies cannot be set by other *.hackclub.com sites, so a neighbour cannot plant a session or CSRF token.
    SESSION_COOKIE_NAME, CSRF_COOKIE_NAME = "__Host-sessionid", "__Host-csrftoken"
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 365 * 86400
    SECURE_SSL_REDIRECT = os.environ.get("DJANGO_SSL_REDIRECT", "0") == "1"

# Production is always behind HTTPS. Set DJANGO_ASSUME_HTTPS=0 only to try the production setup over plain HTTP.
ASSUME_HTTPS = not DEBUG and os.environ.get("DJANGO_ASSUME_HTTPS", "1") == "1"

# Rate limits count per client IP (never stored). Behind a proxy, set RATELIMIT_IP_META_KEY in .env to the
# header that carries the real client IP, or every visitor shares one limit. rsvp.middleware.client_ip reads it,
# so a missing header or a comma-separated list falls back safely instead of crashing django-ratelimit.
RATELIMIT_IP_HEADER = os.environ.get("RATELIMIT_IP_META_KEY") or None
RATELIMIT_IP_META_KEY = "rsvp.middleware.client_ip" if RATELIMIT_IP_HEADER else None
RATELIMIT_VIEW = "rsvp.views.too_many_tries"  # what a blocked request sees (the middleware above calls it)

TAILWIND_CLI_USE_DAISY_UI = True
TAILWIND_CLI_VERSION = "2.10.34"  # tailwind-cli-extra: Tailwind 4.3.3 + daisyUI 5.7.50
TAILWIND_CLI_SRC_CSS = "styles/app.css"
TAILWIND_CLI_DIST_CSS = "css/app.css"

# Live predictions on ship pages (competitions/trials.py): every try starts a paid Vercel VM, so off unless a
# runner runs `vercel_worker.py trials` against this site.
LIVE_PREDICTIONS = os.environ.get("LIVE_PREDICTIONS") == "1"

# Hack Club Auth (auth.hackclub.com, OpenID Connect). Create an app there; its redirect URI is /auth/callback/.
HCA_METADATA_URL = os.environ.get("HCA_METADATA_URL", "https://auth.hackclub.com/.well-known/openid-configuration")
AUTHLIB_OAUTH_CLIENTS = {
    "hackclub": {
        "client_id": os.environ.get("HCA_CLIENT_ID", ""),
        "client_secret": os.environ.get("HCA_CLIENT_SECRET", ""),
    },
    # Hackatime OAuth app (hackatime.hackclub.com/oauth/applications, confidential, scopes profile and read). Its
    # redirect URIs: /hackatime/callback/ on haggle.hackclub.com, haggle.shash.hackclub.app and localhost:8000.
    "hackatime": {
        "client_id": os.environ.get("HACKATIME_CLIENT_ID", ""),
        "client_secret": os.environ.get("HACKATIME_CLIENT_SECRET", ""),
    },
}
# Personal data for Hack Club HQ's YSWS database (rsvp/pii.py, docs/20-pii.md). PII_KEY: one or more Fernet keys, comma
# separated, newest first; only in the server's environment, never derived from SECRET_KEY, so a database dump or a
# leaked SECRET_KEY reveals nothing. Unset: no personal data and no Hackatime token is stored at all.
def _fernet_keys(name):
    """The keys in a comma-separated environment variable. A typo stops the server instead of quietly storing nothing."""
    keys = [key.strip() for key in os.environ.get(name, "").split(",") if key.strip()]
    try:
        [Fernet(key) for key in keys]
    except ValueError:
        raise ImproperlyConfigured(f"{name} holds something that isn't a Fernet key.") from None
    return keys


PII_KEYS = _fernet_keys("PII_KEY")
# The hidden rows and their answers at rest (competitions/sealed.py, docs/17-runner.md): Fernet keys like PII_KEY but their
# own, so neither key opens the other's data. Unset: no answer key can be uploaded. A test run gets a throwaway key.
HIDDEN_ROWS_KEYS = _fernet_keys("HIDDEN_ROWS_KEY") or ([Fernet.generate_key().decode()] if "test" in sys.argv else [])
# HCA_PII_SCOPES=1 also asks Hack Club Auth for birthdate and address. Only an app HQ made "HQ official" may ask: for any
# other app every sign-in fails. On, it also blocks shipping until a person's address and birthday are stored.
HCA_PII_SCOPES = os.environ.get("HCA_PII_SCOPES") == "1"
if HCA_PII_SCOPES and not PII_KEYS:
    raise ImproperlyConfigured("HCA_PII_SCOPES=1 needs PII_KEY: addresses and birthdays would have nowhere safe to go.")
LOGIN_URL = "admin_signin"
# Who may open /admin/: Hack Club ids (ident!...), Slack ids or emails, comma separated. Empty means nobody.
# Hack Club ids and Slack ids must match exactly; emails ignore case. The Hack Club id is the safest: it never changes.
DASHBOARD_ADMINS = {a.strip().lower() if "@" in a else a.strip() for a in os.environ.get("DASHBOARD_ADMINS", "").split(",") if a.strip()}

# Slack bot: SLACK_CHANNELS are the channels the "add me" button joins (ids, comma separated);
# SLACK_LOG_CHANNEL is the private staff channel that gets a line per ship and the alerts. The bot must be in all of them.
SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_CHANNELS = [c for c in os.environ.get("SLACK_CHANNELS", "").split(",") if c]
SLACK_LOG_CHANNEL = os.environ.get("SLACK_LOG_CHANNEL", "")

# The ship runner (docs/17-runner.md) authenticates with this shared secret. Unset: the runner API answers 404.
RUNNER_TOKEN = os.environ.get("RUNNER_TOKEN", "")
# Test servers: only these people may ship (Hack Club ids, Slack ids or emails, comma separated, like DASHBOARD_ADMINS).
# Empty: anyone signed in may. Everyone can still sign in, browse and play ship pages.
SHIP_ONLY = {a.strip().lower() if "@" in a else a.strip() for a in os.environ.get("SHIP_ONLY", "").split(",") if a.strip()}

# GitHub token with no scopes, for reading ships' repos (docs/19-ship-checks.md). Needed in production: without it
# GitHub allows 60 calls an hour for the whole server, and one pre-flight makes about 9.
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")


# The haggle GitHub App (competitions/github_app.py, docs/22-private-repos.md): reads a private repo during the week and
# makes it public after the close. GITHUB_APP_KEY is the app's private key, as the .pem text or its base64 on one line.
# Only in the site's environment: never the runner's, never in the repo, a file or a log. Every token made from it is
# narrowed to one repo. Unset: private repos can't be shipped, exactly as before.
def _private_key(name):
    """The private key in an environment variable as a key object, or None. A bad value stops the server instead of
    quietly turning private repos off. The error never quotes the value."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        pem = raw.encode() if raw.startswith("-----BEGIN") else base64.b64decode(raw, validate=True)
        key = serialization.load_pem_private_key(pem, password=None)
    except (ValueError, TypeError, binascii.Error, UnsupportedAlgorithm):
        key = None
    if not isinstance(key, rsa.RSAPrivateKey):  # GitHub's app keys are RSA
        raise ImproperlyConfigured(f"{name} isn't an RSA private key in PEM or the base64 of one.")
    return key


GITHUB_APP_ID = os.environ.get("GITHUB_APP_ID", "")
GITHUB_APP_SLUG = os.environ.get("GITHUB_APP_SLUG", "")  # the app's name in its github.com/apps/<slug> link
GITHUB_APP_KEY = _private_key("GITHUB_APP_KEY")  # Django's error pages hide settings named *KEY*

# The AI check on ships (docs/19-ship-checks.md): Hack Club AI, then the fallbacks in config/haggle.py AI_FALLBACKS,
# each only if its key is set. No key at all: the AI check is off and ships go on without it.
AI_API_KEY = os.environ.get("AI_API_KEY", "")
AI_FALLBACK_KEYS = {name: os.environ.get(f"{name.upper()}_API_KEY", "") for name in ("horizon", "kavyansh", "devansh")}
if "test" in sys.argv:  # no test holds a real key (a .env may): the ones that need a key set their own and mock requests
    AI_API_KEY, AI_FALLBACK_KEYS = "", {}
    GITHUB_APP_ID, GITHUB_APP_SLUG, GITHUB_APP_KEY = "", "", None

# This server's own address, for links in Slack messages. Canonical links always point at haggle.SITE_URL; a test
# server sets its own here so its DMs and alerts link to itself, and its alerts say they come from a test server.
SERVER_URL = os.environ.get("SERVER_URL", "").rstrip("/")
AI_BASE_URL = os.environ.get("AI_BASE_URL", "https://ai.hackclub.com/proxy/v1")
