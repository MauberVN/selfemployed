"""URL configuration. Access control (login, first launch) is in accounts.middleware."""

from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path

urlpatterns = [
    path("", lambda request: redirect("orders:index"), name="home"),
    path("", include("accounts.urls")),
    path("orders/", include("orders.urls")),
    path("clients/", include("clients.urls")),
    path("services/", include("catalog.urls")),
    path("stats/", include("stats.urls")),
    path("backup/", include("backup.urls")),
    path("settings/", include("preferences.urls")),
    path("admin/", admin.site.urls),
]
