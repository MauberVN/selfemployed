"""Per-request settings cache and the automatic logout.

The lifetime of the session is the setting "automatic logout": the session is renewed on every
request (SESSION_SAVE_EVERY_REQUEST), so it ends only after this many minutes without activity.
"Never" is a very long lifetime (30 days), not a session without an end.
"""

from . import store

NEVER_SECONDS = 30 * 24 * 60 * 60


class PreferencesMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        store.begin_request()
        try:
            response = self.get_response(request)
            user = getattr(request, "user", None)
            if user is not None and user.is_authenticated and hasattr(request, "session"):
                minutes = store.get_preferences().session_timeout_minutes
                request.session.set_expiry(minutes * 60 if minutes else NEVER_SECONDS)
            return response
        finally:
            store.end_request()
