"""Phone numbers: stored as "+<country code><national number>" (at most 13 characters)."""

import re

# code: (digits of the national number, the template shown to the person, national prefixes that
# may be typed instead of the code)
COUNTRIES = {
    "375": (9, "XX XXX-XX-XX", ("80", "0")),
    "7": (10, "XXX XXX-XX-XX", ("8",)),
    "380": (9, "XX XXX-XX-XX", ("0",)),
    "48": (9, "XXX XXX XXX", ()),
    "370": (8, "XXX XXXXX", ("8", "0")),
    "371": (8, "XX XXX XXX", ()),
}
DEFAULT_CODE = "375"
PHONE_REGEX = r"^\+(" + "|".join(f"{code}[0-9]{{{n}}}" for code, (n, _t, _p) in COUNTRIES.items()) + r")$"


class InvalidPhoneError(ValueError):
    """The text cannot be turned into a phone number of a supported country."""


def split_phone(phone: str):
    """"+375291234567" -> ("375", "291234567"); None for anything else."""
    digits = phone[1:] if phone.startswith("+") else ""
    for code, (length, _template, _prefixes) in COUNTRIES.items():
        if digits.startswith(code) and len(digits) == len(code) + length and digits.isdigit():
            return code, digits[len(code):]
    return None


def apply_template(code: str, national: str) -> str:
    digits = iter(national)
    return "".join(next(digits) if char == "X" else char for char in COUNTRIES[code][1])


def normalize_phone(raw: str, code: str = DEFAULT_CODE) -> str:
    """A number typed with "+" may be of any supported country; without it, of the country
    ``code``. Raises InvalidPhoneError."""
    text = (raw or "").strip()
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        if split_phone(f"+{digits}"):
            return f"+{digits}"
        raise InvalidPhoneError(raw)
    length, _template, prefixes = COUNTRIES[code]
    for prefix in (code, *prefixes, ""):
        if digits.startswith(prefix) and len(digits) == len(prefix) + length:
            return f"+{code}{digits[len(prefix):]}"
    raise InvalidPhoneError(raw)
