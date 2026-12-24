"""Django settings for the "selfemployed" project (order management for a self-employed person)."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Secrets and connection parameters live in ".env" (see ".env.example").
load_dotenv(BASE_DIR / ".env")


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ImproperlyConfigured(
            f'Environment variable {name} is not set. Copy ".env.example" to ".env" and fill it in.'
        )
    return value


SECRET_KEY = require_env("DJANGO_SECRET_KEY")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

INSTALLED_APPS = [
    # "accounts" must stay BEFORE "django.contrib.auth": the first app that has a management command
    # of a given name wins, and accounts replaces "changepassword" (a test checks this).
    "accounts",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # project apps
    "core",
    "clients",
    "catalog",
    "orders",
    "stats",
    "backup",
    "preferences",
]

# The settings window is an <iframe> of this same site, so the pages may be framed by themselves.
X_FRAME_OPTIONS = "SAMEORIGIN"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # The interface language and the per-request settings cache.  It wraps everything below it
    # on purpose: even the CSRF failure page and the 404 page speak the chosen language.
    "preferences.middleware.LanguageMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.AccessControlMiddleware",
    # remembers the visited pages for the "back" links (needs the session and the user)
    "core.navigation.NavigationMiddleware",
    # the settings open only in their window, never as a page
    "core.middleware.SettingsFrameOnlyMiddleware",
    # The automatic logout: must stay INSIDE the session middleware (sets the session expiry).
    "preferences.middleware.PreferencesMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "selfemployed.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context.embedded",
                "core.context.theme",
            ],
        },
    },
]

WSGI_APPLICATION = "selfemployed.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "selfemployed"),
        "USER": os.environ.get("DB_USER", "selfemployed"),
        "PASSWORD": require_env("DB_PASSWORD"),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# The texts of the code are written in Russian (they are the message ids of the translation
# catalog), English is the translation in locale/en.  The language is a setting of the
# application (preferences.language), not a browser setting: there is one user.
LANGUAGE_CODE = "ru"
# Language names are written in their own language and are never translated.
LANGUAGES = [("ru", "Русский"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]
# Date and number formats that differ from the ones Django ships (see selfemployed/formats).
FORMAT_MODULE_PATH = ["selfemployed.formats"]
TIME_ZONE = "Europe/Minsk"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- Login and sessions (step 3) ----
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "orders:index"
LOGOUT_REDIRECT_URL = "accounts:login"

# Automatic logout without activity: the session lifetime is renewed on every request. The real
# timeout is the setting "automatic logout" (preferences app); 30 minutes is the default.
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

# ---- Tests only ----
# "manage.py test" uses a hasher with a low work factor (same algorithm and format): without it
# hashing dominates the run time. Normal runs are not affected.
import sys  # noqa: E402

if len(sys.argv) > 1 and sys.argv[1] == "test":
    PASSWORD_HASHERS = ["selfemployed.fast_hasher.FastPBKDF2PasswordHasher"]
    TEST_RUNNER = "core.testing.FrameRunner"

# the address of a script or a style sheet changes when the file does (core/static_versions.py)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "core.static_versions.VersionedStaticStorage"},
}
