"""Access control for the whole site.

1. First launch (no user yet): every page leads to the first-launch wizard (password, then phrase;
   the wizard also has a small form to choose the interface language).
2. After that every page except login / forgot-password / the wizard (and the built-in admin site,
   which has its own login) requires a logged-in user.
3. A person who has just logged in WITHOUT a code phrase on file (an old installation, or after
   "changepassword") is led to the "set a code phrase" page from every other page, the admin
   site included, until a phrase is saved.  The state is a flag in the session, set by the login
   page: no database query on ordinary requests.
4. Pages are marked "no-store" so that the back button does not show private data after logout.
"""

from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.http import urlencode

from .owner import owner_exists
from .passphrase import PENDING_KEY


class AccessControlMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        redirect_response = self._check(request)
        response = redirect_response or self.get_response(request)
        if not request.path.startswith("/" + settings.STATIC_URL.lstrip("/")):
            add_never_cache_headers(response)
        return response

    def _check(self, request):
        path = request.path
        if path.startswith("/" + settings.STATIC_URL.lstrip("/")):
            return None

        if request.user.is_authenticated and request.session.get(PENDING_KEY):
            phrase_url = reverse("accounts:passphrase")
            if path in (phrase_url, reverse("accounts:logout"), reverse("accounts:password_rules")):
                return None
            query = urlencode({"next": request.get_full_path()}) if request.method == "GET" else ""
            return redirect(f"{phrase_url}?{query}" if query else phrase_url)

        if path.startswith("/admin/"):
            return None

        rules_url = reverse("accounts:password_rules")
        setup_urls = (
            reverse("accounts:setup"),
            reverse("accounts:setup_passphrase"),
            reverse("accounts:setup_language"),
            rules_url,
        )
        public_urls = (reverse("accounts:login"), reverse("accounts:forgot"), rules_url)
        login_url = public_urls[0]

        if not owner_exists():
            return None if path in setup_urls else redirect(setup_urls[0])
        if path in setup_urls or path in public_urls:
            return None
        if not request.user.is_authenticated:
            query = urlencode({"next": request.get_full_path()}) if request.method == "GET" else ""
            return redirect(f"{login_url}?{query}" if query else login_url)
        return None
