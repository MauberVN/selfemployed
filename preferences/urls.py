from django.urls import path

from . import views

app_name = "preferences"

urlpatterns = [
    path("", views.index, name="index"),
    path("password/", views.change_password, name="password"),
    path("passphrase/", views.change_passphrase, name="passphrase"),
]
