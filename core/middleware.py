"""The settings have no page of their own.

They open in a window over the current page (an <iframe> of this site, see
static/js/settings-window.js).  Browsers mark the request of such a frame with
``Sec-Fetch-Dest: iframe``; an address under ``/settings/`` typed into the address bar (or opened
in a tab) is answered as if there were nothing there.
"""

from django.http import Http404
from django.urls import reverse


class SettingsFrameOnlyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.prefix = None

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if self.prefix is None:
            self.prefix = reverse("preferences:index")
        # the window also saves a setting in the background; a foreign site cannot send this header
        background = request.method == "POST" and request.headers.get("X-Requested-With") == "fetch"
        if request.path.startswith(self.prefix) and not background and request.headers.get("Sec-Fetch-Dest") != "iframe":
            raise Http404("The settings open only in their window.")
        return None
