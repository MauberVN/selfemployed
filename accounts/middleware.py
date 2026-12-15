"""Access control for the whole site.

1. First launch (no user yet): every page leads to the "set a password" page.
2. After that every page except login/setup (and the built-in admin site, which has its own
   login) requires a logged-in user.
3. Pages are marked "no-store" so that the back button does not show private data after logout.
"""

from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.http import urlencode

from .owner import owner_exists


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
        if path.startswith("/" + settings.STATIC_URL.lstrip("/")) or path.startswith("/admin/"):
            return None

        setup_url = reverse("accounts:setup")
        login_url = reverse("accounts:login")

        if not owner_exists():
            return None if path == setup_url else redirect(setup_url)
        if path in (setup_url, login_url):
            return None
        if not request.user.is_authenticated:
            query = urlencode({"next": request.get_full_path()}) if request.method == "GET" else ""
            return redirect(f"{login_url}?{query}" if query else login_url)
        return None
