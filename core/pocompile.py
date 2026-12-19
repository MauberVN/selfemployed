"""Reading ``.po`` files and writing ``.mo`` files with the standard library only.

The application ships the compiled catalog (``locale/en/LC_MESSAGES/django.mo``) in the
repository, so running it needs no GNU gettext.  This module is what turns the text catalog into the
binary one (``python scripts/compile_messages.py``) and what the tests use to check that the two
files are in step.  It understands what the catalog uses: ``msgctxt``, ``msgid``, ``msgid_plural``,
``msgstr`` and ``msgstr[n]``, comments, the ``fuzzy`` flag and multi-line strings.
"""

import ast
import struct
from dataclasses import dataclass, field


@dataclass
class Entry:
    msgid: str = ""
    msgstr: str = ""
    msgctxt: str | None = None
    msgid_plural: str | None = None
    plurals: dict = field(default_factory=dict)  # n -> msgstr[n]
    fuzzy: bool = False
    line: int = 0


def _unquote(text: str) -> str:
    return ast.literal_eval(text.strip())


def parse_po(text: str) -> list[Entry]:
    entries: list[Entry] = []
    current: Entry | None = None
    target = None  # where continuation lines go: ("msgid"|"msgstr"|..., plural index)
    flags_fuzzy = False

    def finish():
        nonlocal current
        if current is not None and (current.msgid or current.msgstr or current.plurals):
            entries.append(current)
        current = None

    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            finish()
            flags_fuzzy = False
            target = None
            continue
        if line.startswith("#"):
            if line.startswith("#,") and "fuzzy" in line:
                flags_fuzzy = True
            continue
        if line.startswith('"'):
            value = _unquote(line)
            kind, index = target
            if kind == "msgstr_n":
                current.plurals[index] += value
            else:
                setattr(current, kind, getattr(current, kind) + value)
            continue
        keyword, _, rest = line.partition(" ")
        if keyword == "msgctxt":
            finish()
            current = Entry(fuzzy=flags_fuzzy, line=number, msgctxt=_unquote(rest))
            target = ("msgctxt", None)
            continue
        if keyword == "msgid":
            if current is None or current.msgid or current.msgstr:
                finish()
                current = Entry(fuzzy=flags_fuzzy, line=number)
            current.msgid = _unquote(rest)
            target = ("msgid", None)
        elif keyword == "msgid_plural":
            current.msgid_plural = _unquote(rest)
            target = ("msgid_plural", None)
        elif keyword == "msgstr":
            current.msgstr = _unquote(rest)
            target = ("msgstr", None)
        elif keyword.startswith("msgstr["):
            index = int(keyword[len("msgstr["):-1])
            current.plurals[index] = _unquote(rest)
            target = ("msgstr_n", index)
        else:
            raise ValueError(f"line {number}: unexpected {line[:40]!r}")
    finish()
    return entries


def catalog_messages(entries: list[Entry]) -> dict[bytes, bytes]:
    """The pairs that go into the .mo file (fuzzy and untranslated entries are left out)."""
    messages: dict[bytes, bytes] = {}
    for entry in entries:
        if entry.fuzzy and entry.msgid:
            continue
        key = entry.msgid
        if entry.msgctxt is not None:
            key = f"{entry.msgctxt}\x04{key}"
        if entry.msgid_plural is not None:
            if not any(entry.plurals.values()):
                continue
            key = f"{key}\x00{entry.msgid_plural}"
            value = "\x00".join(entry.plurals[n] for n in sorted(entry.plurals))
        else:
            if not entry.msgstr:
                continue
            value = entry.msgstr
        messages[key.encode("utf-8")] = value.encode("utf-8")
    return messages


def compile_mo(entries: list[Entry]) -> bytes:
    """The bytes of the .mo file (GNU format, little-endian, no hash table)."""
    messages = catalog_messages(entries)
    keys = sorted(messages)
    ids = b""
    strs = b""
    offsets = []
    for key in keys:
        offsets.append((len(ids), len(key), len(strs), len(messages[key])))
        ids += key + b"\x00"
        strs += messages[key] + b"\x00"
    keystart = 7 * 4 + 16 * len(keys)
    valuestart = keystart + len(ids)
    key_index = []
    value_index = []
    for id_off, id_len, str_off, str_len in offsets:
        key_index.append((id_len, id_off + keystart))
        value_index.append((str_len, str_off + valuestart))
    output = struct.pack("<Iiiiiii", 0x950412DE, 0, len(keys), 7 * 4, 7 * 4 + len(keys) * 8, 0, 0)
    for length, offset in key_index:
        output += struct.pack("<ii", length, offset)
    for length, offset in value_index:
        output += struct.pack("<ii", length, offset)
    return output + ids + strs
