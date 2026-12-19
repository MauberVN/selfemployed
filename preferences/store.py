"""Access to the settings row.

``get_preferences()`` is called many times per page (every amount is formatted with the currency
of the settings), so inside a request the row is read once: ``PreferencesMiddleware`` switches the
per-request cache on.  Outside of a request (tests, management commands) the row is read every
time, so nothing can be stale.
"""

import threading

_state = threading.local()


def get_preferences():
    from .models import Preferences

    if getattr(_state, "enabled", False):
        cached = getattr(_state, "value", None)
        if cached is None:
            cached = _state.value = Preferences.objects.get_or_create(pk=1)[0]
        return cached
    return Preferences.objects.get_or_create(pk=1)[0]


def begin_request() -> None:
    _state.enabled = True
    _state.value = None


def end_request() -> None:
    _state.enabled = False
    _state.value = None


def forget_cached() -> None:
    _state.value = None
