"""Per-request settings: the interface language, the settings cache and the automatic logout.

Two middleware classes, because they have to sit in different places of the chain:

* ``LanguageMiddleware`` wraps everything (right after ``SecurityMiddleware``).  It switches on
  the per-request settings cache (the row of settings is read once per request, see ``store``)
  and activates the interface language.  The language is a setting of the application
  (``Preferences.language``), not a browser setting: the application has one user.  Being the
  outermost, it makes even the CSRF failure page and the 404 page speak the chosen language.
* ``PreferencesMiddleware`` sits INSIDE the session middleware and sets the lifetime of the
  session (the automatic logout).  The session is renewed on every request
  (``SESSION_SAVE_EVERY_REQUEST``), so it ends only after this many minutes without activity.
  "Never" is a very long lifetime (30 days), not a session without an end.  It must stay inside
  ``SessionMiddleware``: the expiry has to be set before the session is saved and the cookie sent.
"""

from django.conf import settings
from django.utils import translation

from . import store

NEVER_SECONDS = 30 * 24 * 60 * 60


def supported_language(code: str) -> str:
    """The code itself if the application has that language, otherwise the default one."""
    return code if code in dict(settings.LANGUAGES) else settings.LANGUAGE_CODE


class LanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        store.begin_request()
        try:
            translation.activate(supported_language(store.get_preferences().language))
            request.LANGUAGE_CODE = translation.get_language()
            response = self.get_response(request)
            if "Content-Language" not in response:
                response.headers["Content-Language"] = request.LANGUAGE_CODE
            return response
        finally:
            store.end_request()
            # the next request (or test) must not inherit the language of this one
            translation.deactivate()


class PreferencesMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and hasattr(request, "session"):
            minutes = store.get_preferences().session_timeout_minutes
            request.session.set_expiry(minutes * 60 if minutes else NEVER_SECONDS)
        return response
