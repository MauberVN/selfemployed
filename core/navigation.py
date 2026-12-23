"""Back links that lead to the page the person really came from.

A fixed link such as "К списку заказов" forgets what was open before: the filters of the list,
the page of the list, the client or the order the person came through.  Here the pages that were
visited are remembered in the session, and a back link points to the page that was open before
the current one.

* ``RECORDED`` pages (lists, the calendar, the archive, the order and the client page) are
  written to the stack.  A page that is already in the stack cuts it back to that page, so going
  "back" and then forward again does not pile up copies.
* Pages that only edit or delete something (forms, deletion dialogs) are never recorded.  Their
  back link leads to the page they were opened from, the last one in the stack, and after saving
  the person lands on a recorded page again.
* Without history (a bookmark, a fresh session) the page's own default is used.

Only addresses of this site are ever stored or followed.
"""

from django.urls import Resolver404, resolve
from django.utils.translation import gettext_lazy as _

SESSION_KEY = "nav_stack"
MAX_PAGES = 30

# (app namespace, url name) of the pages that are written to the stack
RECORDED = {
    ("orders", "index"),
    ("orders", "calendar"),
    ("orders", "archive"),
    ("orders", "detail"),
    ("clients", "list"),
    ("clients", "detail"),
    ("catalog", "list"),
    ("stats", "index"),
}

# the wording of a back link by the page it leads to
LABELS = {
    ("orders", "index"): _("К списку заказов"),
    ("orders", "calendar"): _("К календарю"),
    ("orders", "archive"): _("К архиву"),
    ("orders", "detail"): _("К заказу"),
    ("clients", "list"): _("К списку клиентов"),
    ("clients", "detail"): _("К карточке клиента"),
    ("catalog", "list"): _("К списку услуг"),
    ("stats", "index"): _("К статистике"),
}


def _page_key(request):
    match = getattr(request, "resolver_match", None)
    return (match.app_name, match.url_name) if match else (None, None)


def _stack(request) -> list:
    stack = request.session.get(SESSION_KEY)
    return [str(item) for item in stack] if isinstance(stack, list) else []


def _position(stack: list, path: str) -> int:
    """Where this page is in the stack (the query is ignored), or the end of the stack."""
    bare = path.split("?", 1)[0]
    return next((i for i, item in enumerate(stack) if item.split("?", 1)[0] == bare), len(stack))


def back_target(request, default_url: str, default_label):
    """(address, wording) of the back link of the current page."""
    stack = _stack(request)
    path = request.get_full_path()
    if _page_key(request) in RECORDED:
        index = _position(stack, path)
        target = stack[index - 1] if index > 0 else None
    else:
        target = stack[-1] if stack else None
    if not target or target == path:
        return default_url, default_label
    try:
        match = resolve(target.split("?", 1)[0])
    except Resolver404:
        return default_url, default_label
    label = LABELS.get((match.app_name, match.url_name))
    return (target, label) if label else (default_url, default_label)


def remember(request) -> None:
    """Write the current (recorded) page to the stack."""
    stack = _stack(request)
    path = request.get_full_path()
    stack = stack[: _position(stack, path)] + [path]
    stack = stack[-MAX_PAGES:]
    if request.session.get(SESSION_KEY) != stack:
        request.session[SESSION_KEY] = stack


class NavigationMiddleware:
    """Fills the stack of visited pages; sits after the access control (needs the user)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.method == "GET"
            and response.status_code == 200
            and getattr(request, "user", None) is not None
            and request.user.is_authenticated
            and request.headers.get("Sec-Fetch-Dest") != "iframe"
            and _page_key(request) in RECORDED
        ):
            remember(request)
        return response

