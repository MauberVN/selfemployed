"""Static addresses that change with the file.

A browser may keep a script or a style sheet and not ask the server again, so after an update of
the project the old one would still run (also inside the settings window, which reloading the
page does not refresh). The time of the last change in the address prevents that.
"""

import os

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class VersionedStaticStorage(StaticFilesStorage):
    def url(self, name):
        address = super().url(name)
        path = finders.find(name) if name.endswith((".js", ".css")) else None
        return f"{address}?v={int(os.path.getmtime(path))}" if path else address
