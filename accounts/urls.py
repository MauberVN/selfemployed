from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("setup/", views.setup, name="setup"),
    path("setup/passphrase/", views.setup_passphrase, name="setup_passphrase"),
    path("setup/language/", views.setup_language, name="setup_language"),
    path("login/", views.login_view, name="login"),
    path("forgot/", views.forgot_password, name="forgot"),
    path("logout/", views.logout_view, name="logout"),
    path("passphrase/", views.forced_passphrase, name="passphrase"),
    path("password-rules/", views.password_rules, name="password_rules"),
]
