"""Template context shared by all pages."""


def embedded(request):
    """True when the page is shown inside the settings window (an <iframe> of the same site).

    Browsers send ``Sec-Fetch-Dest: iframe`` for such a request, also after redirects, so no
    parameter has to be carried from page to page. An embedded page has no navigation bar.
    """
    return {"is_embedded": request.headers.get("Sec-Fetch-Dest") == "iframe"}
