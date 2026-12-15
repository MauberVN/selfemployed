"""Phone number normalization: everything is stored as +375XXXXXXXXX (13 characters)."""

import re


class InvalidPhoneError(ValueError):
    """The text cannot be turned into a Belarusian phone number."""


def normalize_phone(raw: str) -> str:
    """Turn "+375 29 123-45-67", "8 029 123-45-67", "029 123 45 67" or "291234567" into
    "+375291234567". Raises InvalidPhoneError for anything else."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("375"):
        national = digits[3:]
    elif len(digits) == 11 and digits.startswith("80"):
        national = digits[2:]
    elif len(digits) == 10 and digits.startswith("0"):
        national = digits[1:]
    elif len(digits) == 9:
        national = digits
    else:
        raise InvalidPhoneError(raw)
    return f"+375{national}"
