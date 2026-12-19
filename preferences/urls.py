from django.urls import path

from accounts.views import set_passphrase

from . import views

app_name = "preferences"

urlpatterns = [
    path("", views.index, name="index"),
    path("password/", views.change_password, name="password"),
    # the code phrase belongs to the account (accounts app); its page lives under /settings/
    path("passphrase/", set_passphrase, name="passphrase"),
]
