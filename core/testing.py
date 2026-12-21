"""Test support.

The settings open only in a frame (core/middleware.py), and a browser marks the request of a
frame with ``Sec-Fetch-Dest: iframe``.  The test client does the same for the addresses under
``/settings/``, so the tests can read and send the settings pages as the window does.  A test
that wants the request of a plain tab uses ``django.test.Client`` itself.
"""

from django.test import Client
from django.test.runner import DiscoverRunner
from django.test.testcases import SimpleTestCase
from django.urls import reverse


class SettingsFrameClient(Client):
    def generic(self, method, path, *args, **extra):
        if path.startswith(reverse("preferences:index")):
            extra.setdefault("HTTP_SEC_FETCH_DEST", "iframe")
        return super().generic(method, path, *args, **extra)


class FrameRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        SimpleTestCase.client_class = SettingsFrameClient
