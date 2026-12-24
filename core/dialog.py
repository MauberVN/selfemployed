"""The "add" forms (client, service, order) have no page of their own.

They open in a window over the current page: an <iframe> of this site inside a <dialog>
(static/js/create-window.js). A GET outside such a frame is answered "not found". After a
successful save the frame does not follow the redirect itself: it tells the page behind to go
there, so the confirmation message is shown on the whole page.
"""

from functools import wraps

from django.http import Http404
from django.shortcuts import render


def dialog_only(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        framed = request.headers.get("Sec-Fetch-Dest") == "iframe"
        if request.method == "GET" and not framed:
            raise Http404("This form opens only in its window.")
        response = view(request, *args, **kwargs)
        if framed and response.status_code == 302:
            # after adding, the person stays on the page they were on
            target = "" if request.path.endswith("/new/") else response["Location"]
            return render(request, "core/dialog_done.html", {"target": target})
        return response

    return wrapper
