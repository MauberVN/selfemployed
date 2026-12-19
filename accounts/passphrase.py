"""The code phrase: a second secret chosen by the owner, used only to get back in after the
password is forgotten ("Forgot password?" -> phrase -> new password).

* Normalized before hashing: Unicode NFKC, lower case, one space between words.  So a different
  case or extra spaces do not matter, but every letter does.
* Only the hash is stored (``OwnerSecurity``), by the same hasher as the password.
* Whoever knows the phrase can set a new password, so the phrase is only as safe as the weaker of
  the two secrets: the requirements are not softer than those for the password.
"""

import unicodedata

from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import OwnerSecurity

MIN_WORDS = 3
MIN_LENGTH = 16
MAX_LENGTH = 200

# Session flag: the person has just logged in with the password but has no phrase yet; every page
# except the "set a phrase" page and logout leads to that page (see middleware.py).
PENDING_KEY = "passphrase_pending"


def normalize(phrase: str) -> str:
    text = unicodedata.normalize("NFKC", phrase or "").casefold()
    return " ".join(text.split())


def validate(phrase: str, *, password: str | None = None, password_hash: str | None = None) -> None:
    """Raise ``ValidationError`` (a list of messages) if the phrase is not acceptable.

    The phrase must not equal the password.  With the plain password this is compared after the
    same normalization; with only the hash (first-launch wizard keeps nothing else) the phrase is
    compared as typed and as normalized.
    """
    normalized = normalize(phrase)
    words = normalized.split(" ") if normalized else []
    errors = []
    if len(words) < MIN_WORDS:
        errors.append(_("Фраза должна состоять не менее чем из %(n)d слов.") % {"n": MIN_WORDS})
    elif len(set(words)) < MIN_WORDS:
        errors.append(_("Слова во фразе не должны повторяться: нужно не менее %(n)d разных слов.") % {"n": MIN_WORDS})
    if len(normalized) < MIN_LENGTH:
        errors.append(
            _("Фраза слишком короткая: нужно не менее %(n)d символов, сейчас %(now)d.")
            % {"n": MIN_LENGTH, "now": len(normalized)}
        )
    if len(normalized) > MAX_LENGTH:
        errors.append(_("Фраза слишком длинная: не более %(n)d символов.") % {"n": MAX_LENGTH})
    if not errors and _same_as_password(phrase, normalized, password, password_hash):
        errors.append(_("Кодовая фраза не должна совпадать с паролем."))
    if errors:
        raise ValidationError(errors)


def _same_as_password(phrase, normalized, password, password_hash) -> bool:
    if password is not None:
        return normalize(password) == normalized
    if password_hash:
        return check_password(phrase, password_hash) or check_password(normalized, password_hash)
    return False


def _row() -> OwnerSecurity:
    return OwnerSecurity.objects.get_or_create(pk=1)[0]


def has_passphrase() -> bool:
    return OwnerSecurity.objects.filter(pk=1).exclude(passphrase_hash="").exists()


def passphrase_set_at():
    return OwnerSecurity.objects.filter(pk=1).values_list("passphrase_set_at", flat=True).first()


def set_passphrase(phrase: str) -> None:
    row = _row()
    row.passphrase_hash = make_password(normalize(phrase))
    row.passphrase_set_at = timezone.now()
    row.save()


def clear_passphrase() -> None:
    row = _row()
    row.passphrase_hash = ""
    row.passphrase_set_at = None
    row.save()


def verify(phrase: str) -> bool:
    """Is this the phrase?  False also when no phrase is set."""
    row = OwnerSecurity.objects.filter(pk=1).first()
    if row is None or not row.passphrase_hash:
        return False
    normalized = normalize(phrase)

    def upgrade(raw):  # the hasher's work factor was raised since the phrase was saved
        row.passphrase_hash = make_password(raw)
        row.save(update_fields=["passphrase_hash"])

    return check_password(normalized, row.passphrase_hash, setter=upgrade)


def equals_password(password: str) -> bool:
    """Would this password be the stored phrase?  (The password must not equal the phrase.)"""
    return bool(password) and has_passphrase() and verify(password)
