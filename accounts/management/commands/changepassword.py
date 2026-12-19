"""``python manage.py changepassword`` for the single owner.

It replaces Django's command of the same name (the "accounts" app is listed BEFORE
"django.contrib.auth" in INSTALLED_APPS, so this one is found first; a test guards the order).
Differences:

* the user name is optional: the login form has no user name, so the owner's account is used;
* after the password is changed the code phrase is DELETED: whoever had access to the console
  and the old phrase must not keep a way in, so the application asks for a new phrase at the
  next login;
* the pauses after failed logins and phrase attempts are reset: this command is the way back in
  for a locked-out owner.
"""

from django.contrib.auth.management.commands import changepassword as django_command

from accounts import passphrase, throttle
from accounts.owner import get_owner


class Command(django_command.Command):
    help = (
        "Change the password of the owner (the user name can be omitted). The code phrase is "
        "deleted and the pauses after failed attempts are reset."
    )

    def handle(self, *args, **options):
        if not options.get("username"):
            owner = get_owner()
            if owner is not None:
                options["username"] = owner.get_username()
        result = super().handle(*args, **options)  # raises CommandError on failure: nothing below runs
        passphrase.clear_passphrase()
        throttle.reset(throttle.LOGIN)
        throttle.reset(throttle.RECOVERY)
        self.stdout.write(
            "The code phrase was deleted: the application will ask for a new one at the next login."
        )
        return result
