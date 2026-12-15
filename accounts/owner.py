"""The single owner account.

The application has exactly one user. The login form has no username field: the username is
looked up here. A fixed service name is used when the account is created by the setup page.
"""

from django.contrib.auth import get_user_model

OWNER_USERNAME = "owner"


def get_owner():
    """Return the only user of the application, or None before the first launch."""
    return get_user_model().objects.order_by("pk").first()


def owner_exists() -> bool:
    return get_user_model().objects.exists()
