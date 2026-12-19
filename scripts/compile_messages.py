"""Compile locale/*/LC_MESSAGES/django.po into django.mo without GNU gettext.

    python scripts/compile_messages.py

Run it after editing a translation (the ``msgstr`` lines of a ``.po`` file).  The compiled
``django.mo`` files are kept in the repository, so a normal run of the application does not need it.
New texts are added to the catalog with ``python manage.py makemessages -l en`` (this one needs
GNU gettext), and then translated in the ``.po`` file.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.pocompile import compile_mo, parse_po  # noqa: E402


def main() -> int:
    paths = sorted((ROOT / "locale").glob("*/LC_MESSAGES/django.po"))
    if not paths:
        print("No .po files under locale/.")
        return 1
    for po_path in paths:
        entries = parse_po(po_path.read_text(encoding="utf-8"))
        missing = [e for e in entries if e.msgid and not e.fuzzy and not (e.msgstr or any(e.plurals.values()))]
        fuzzy = [e for e in entries if e.fuzzy and e.msgid]
        for e in missing + fuzzy:
            print(f"{po_path.relative_to(ROOT)}:{e.line}: not translated or fuzzy: {e.msgid[:60]!r}")
        mo_path = po_path.with_suffix(".mo")
        mo_path.write_bytes(compile_mo(entries))
        print(f"{mo_path.relative_to(ROOT)}: written ({len(entries)} entries)")
        if missing or fuzzy:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
