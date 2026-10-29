import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-secret")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django_cotton",
    "django_tailwind_cli",
    "competitions",
    "rsvp",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "rsvp.middleware.visitor_cookies",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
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

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "assets"]

TAILWIND_CLI_USE_DAISY_UI = True
TAILWIND_CLI_VERSION = "2.10.34"  # tailwind-cli-extra: Tailwind 4.3.3 + daisyUI 5.7.50
TAILWIND_CLI_SRC_CSS = "styles/app.css"
TAILWIND_CLI_DIST_CSS = "css/app.css"

# Hack Club Auth (auth.hackclub.com, OpenID Connect). Create an app there; its redirect URI is /auth/callback/.
AUTHLIB_OAUTH_CLIENTS = {
    "hackclub": {
        "client_id": os.environ.get("HCA_CLIENT_ID", ""),
        "client_secret": os.environ.get("HCA_CLIENT_SECRET", ""),
    }
}
LOGIN_URL = "admin_signin"
# Who may open /admin/: Hack Club ids, emails or Slack ids, comma separated.
DASHBOARD_ADMINS = set(filter(None, os.environ.get("DASHBOARD_ADMINS", "").split(",")))

# Slack bot: SLACK_CHANNELS are the channels the "add me" button joins (ids, comma separated);
# SLACK_LOG_CHANNEL is the private channel that gets one message per sign-up. The bot must be in all of them.
SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_CHANNELS = [c for c in os.environ.get("SLACK_CHANNELS", "").split(",") if c]
SLACK_LOG_CHANNEL = os.environ.get("SLACK_LOG_CHANNEL", "")
