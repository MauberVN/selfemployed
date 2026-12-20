"""Backup format, export and import (stage 2).

A backup is a ZIP archive with two JSON files:

* ``manifest.json`` - what the archive is: application id, format version, creation time, the
  latest migration of every data app and the number of rows per table;
* ``data.json``     - ``{table name: [row, ...]}`` for the six data tables (parents first).

The archive can be encrypted with AES-256 (WinZip AES, library ``pyzipper``).  The password hash of
the owner is **not** part of the backup: only the six data tables are exported.

Why not ``dumpdata``: Django's JSON encoder cuts times to milliseconds, so a restored
``planned_at`` could differ from the original.  Here every field is written by one small codec
(``_encode`` / ``_decode``); a new model field is exported automatically.

Import mode is "replace all data": the six tables are emptied and filled from the archive in ONE
transaction, so a bad archive leaves the current data untouched.

Triggers and import: the trigger on ``order_items`` recalculates ``planned_at`` of an order every
time an item is inserted, which would overwrite a planned date typed by hand.  So the import first
inserts everything and then writes the exported ``planned_at`` back with one more UPDATE (the
UPDATE trigger keeps it, because the status and ``accepted_at`` do not change).  This needs no
DDL and no extra privileges, unlike ``ALTER TABLE ... DISABLE TRIGGER``.
"""

import io
import json
import zipfile
import zlib
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal

import pyzipper
import pyzipper.zipfile as pyzipper_zipfile
from django.core.exceptions import ValidationError
from django.core.management.color import no_style
from django.db import DatabaseError, connection, models, transaction
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone
from django.utils.translation import gettext as _

from catalog.models import Service
from clients.models import Client
from orders.models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem
from preferences.models import Preferences

APP_ID = "selfemployed-backup"
FORMAT_VERSION = 1
MANIFEST_NAME = "manifest.json"
DATA_NAME = "data.json"

# Parents first: this is also the order of insertion.
MODELS = [Service, Client, Order, OrderItem, ArchivedOrder, ArchivedOrderItem]
DATA_APPS = ("catalog", "clients", "orders", "preferences")

# The settings are one row, not a table of records: they travel under their own key. An archive
# made before the settings existed has no such key; restoring it leaves the current settings as
# they are.
SETTINGS_KEY = "preferences"

MAX_ARCHIVE_BYTES = 50 * 1024 * 1024  # size of the uploaded file
MAX_UNPACKED_BYTES = 200 * 1024 * 1024  # size of every file inside, after unpacking (zip bomb guard)
BATCH_SIZE = 1000

# pyzipper ships its own copy of the zipfile module, so its BadZipFile is a different class
# from zipfile.BadZipFile: both have to be caught.
_BAD_ZIP = (zipfile.BadZipFile, pyzipper_zipfile.BadZipFile)


class BackupError(Exception):
    """The archive cannot be used. The message is meant for the person and is in Russian."""


class BackupPasswordError(BackupError):
    """The archive is encrypted and the password is missing or wrong."""


def table_name(model) -> str:
    return model._meta.db_table


def _fields(model):
    """Stored fields of a model; generated columns are computed by the database."""
    return [f for f in model._meta.concrete_fields if not f.generated]


# ---------------------------------------------------------------- values <-> JSON

def _encode(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(dt_timezone.utc).isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, timedelta):
        return value // timedelta(microseconds=1)
    return value


def _decode(field, raw):
    """JSON value -> Python value of a model field. Raises ValidationError."""
    if raw is None:
        if not field.null:
            raise ValidationError(_("значение не может быть пустым"))
        return None
    if isinstance(raw, (dict, list)):
        raise ValidationError(_("недопустимое значение"))
    if isinstance(field, models.DurationField):
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValidationError(_("длительность должна быть целым числом микросекунд"))
        return timedelta(microseconds=raw)
    if isinstance(field, models.DateTimeField):
        if not isinstance(raw, str):
            raise ValidationError(_("дата должна быть строкой"))
        value = field.to_python(raw)
        if timezone.is_naive(value):
            raise ValidationError(_("в дате нет часового пояса"))
        return value
    return field.to_python(raw)


def _row_to_instance(model, row, index):
    if not isinstance(row, dict):
        raise BackupError(
            _("Таблица «%(table)s», запись %(n)s: ожидался объект.")
            % {"table": table_name(model), "n": index}
        )
    pk_name = model._meta.pk.attname
    if pk_name not in row:
        raise BackupError(
            _("Таблица «%(table)s», запись %(n)s: нет поля «%(field)s».")
            % {"table": table_name(model), "n": index, "field": pk_name}
        )
    kwargs = {}
    for field in _fields(model):
        if field.attname not in row:
            continue  # an older archive: the default of the field is used
        try:
            kwargs[field.attname] = _decode(field, row[field.attname])
        except ValidationError as exc:
            raise BackupError(
                _("Таблица «%(table)s», запись %(n)s, поле «%(field)s»: %(why)s.")
                % {
                    "table": table_name(model),
                    "n": index,
                    "field": field.attname,
                    "why": " ".join(exc.messages).rstrip("."),
                }
            ) from exc
    return model(**kwargs)


# ---------------------------------------------------------------- schema

def current_schema() -> dict:
    """The latest migration of every data app: ``{"orders": "0004_delete_procedures", ...}``."""
    loader = MigrationLoader(None)
    return {app: name for app, name in loader.graph.leaf_nodes() if app in DATA_APPS}


def _check_schema(schema):
    if not isinstance(schema, dict):
        raise BackupError(_("В описании архива нет сведений о версии базы данных."))
    known = MigrationLoader(None).graph.nodes
    for app, name in schema.items():
        if (app, name) not in known:
            raise BackupError(
                _(
                    "Архив создан более новой версией приложения (неизвестная миграция "
                    "%(app)s.%(name)s). Обновите приложение и повторите."
                )
                % {"app": app, "name": name}
            )


# ---------------------------------------------------------------- export

def current_counts() -> dict:
    return {table_name(model): model.objects.count() for model in MODELS}


def build_backup(password: str = "") -> bytes:
    """Return the bytes of a backup archive; encrypted when `password` is not empty."""
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        if outermost:
            # One consistent picture of all six tables even if something changes meanwhile.
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = {}
        for model in MODELS:
            fields = _fields(model)
            data[table_name(model)] = [
                {f.attname: _encode(getattr(obj, f.attname)) for f in fields}
                for obj in model.objects.order_by("pk").iterator()
            ]
    data[SETTINGS_KEY] = [
        {f.attname: _encode(getattr(obj, f.attname)) for f in _fields(Preferences)}
        for obj in Preferences.objects.order_by("pk")
    ]
    manifest = {
        "app": APP_ID,
        "format_version": FORMAT_VERSION,
        "created_at": timezone.now().astimezone(dt_timezone.utc).isoformat(),
        "schema": current_schema(),
        "counts": {name: len(rows) for name, rows in data.items() if name != SETTINGS_KEY},
    }
    return _pack(
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        password,
    )


def _pack(manifest: bytes, data: bytes, password: str) -> bytes:
    buffer = io.BytesIO()
    with pyzipper.AESZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if password:
            archive.setpassword(password.encode("utf-8"))
            archive.setencryption(pyzipper.WZ_AES, nbits=256)
        archive.writestr(MANIFEST_NAME, manifest)
        archive.writestr(DATA_NAME, data)
    return buffer.getvalue()


# ---------------------------------------------------------------- reading an archive

def _read_member(archive, name: str) -> bytes:
    with archive.open(name) as member:
        content = member.read(MAX_UNPACKED_BYTES + 1)
    if len(content) > MAX_UNPACKED_BYTES:
        raise BackupError(_("Файл в архиве слишком большой."))
    return content


def read_archive(raw: bytes, password: str = ""):
    """Open an archive and return ``(manifest, data)``; nothing is written to the database."""
    try:
        archive = pyzipper.AESZipFile(io.BytesIO(raw))
    except (*_BAD_ZIP, EOFError, OSError, NotImplementedError) as exc:
        raise BackupError(_("Это не архив резервной копии (файл не открывается как ZIP).")) from exc

    with archive:
        members = archive.infolist()
        names = sorted(info.filename for info in members)
        if names != sorted([MANIFEST_NAME, DATA_NAME]):
            raise BackupError(
                _("В архиве должны быть ровно два файла: %(a)s и %(b)s.")
                % {"a": MANIFEST_NAME, "b": DATA_NAME}
            )
        if sum(info.file_size for info in members) > MAX_UNPACKED_BYTES:
            raise BackupError(_("Архив слишком большой после распаковки."))

        if any(info.flag_bits & 0x1 for info in members):
            if not password:
                raise BackupPasswordError(_("Архив зашифрован: введите пароль."))
            archive.setpassword(password.encode("utf-8"))
        try:
            manifest_raw = _read_member(archive, MANIFEST_NAME)
            data_raw = _read_member(archive, DATA_NAME)
        except RuntimeError as exc:
            raise BackupPasswordError(_("Неверный пароль.")) from exc
        except (*_BAD_ZIP, zlib.error, EOFError, OSError) as exc:
            raise BackupError(_("Архив повреждён.")) from exc

    try:
        manifest = json.loads(manifest_raw.decode("utf-8"))
        data = json.loads(data_raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise BackupError(_("Файлы в архиве повреждены (это не JSON).")) from exc

    _check_manifest(manifest)
    if not isinstance(data, dict):
        raise BackupError(_("Файл данных имеет неверную структуру."))
    for model in MODELS:
        if not isinstance(data.get(table_name(model)), list):
            raise BackupError(
                _("В архиве нет таблицы «%(table)s».") % {"table": table_name(model)}
            )
    if SETTINGS_KEY in data and (
        not isinstance(data[SETTINGS_KEY], list) or len(data[SETTINGS_KEY]) > 1
    ):
        raise BackupError(_("Настройки в архиве записаны неверно."))
    return manifest, data


def _check_manifest(manifest):
    if not isinstance(manifest, dict) or manifest.get("app") != APP_ID:
        raise BackupError(_("Это не резервная копия приложения «Учёт заказов»."))
    version = manifest.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise BackupError(_("В архиве не указана версия формата."))
    if version > FORMAT_VERSION:
        raise BackupError(
            _("Архив создан более новой версией приложения (формат %(v)s). Обновите приложение.")
            % {"v": version}
        )
    if version < 1:
        raise BackupError(_("Неизвестная версия формата архива."))
    _check_schema(manifest.get("schema"))


# ---------------------------------------------------------------- import

def _wipe_tables():
    # TRUNCATE is refused while deferred foreign-key checks of earlier statements of the same
    # transaction are pending: run them now.
    connection.check_constraints()
    tables = [table_name(model) for model in MODELS]
    with connection.cursor() as cursor:
        for statement in connection.ops.sql_flush(no_style(), tables, reset_sequences=True):
            cursor.execute(statement)


def _reset_sequences():
    with connection.cursor() as cursor:
        for statement in connection.ops.sequence_reset_sql(no_style(), MODELS):
            cursor.execute(statement)


def _database_message(exc: DatabaseError) -> str:
    diag = getattr(exc.__cause__, "diag", None)
    constraint = getattr(diag, "constraint_name", None)
    if (
        not constraint
        and getattr(diag, "sqlstate", None) == "22P02"  # invalid_text_representation, in any server language
        and "order_status" in (getattr(diag, "message_primary", "") or "")
    ):
        # a status that is not in the database type order_status (accepted / completed / canceled)
        constraint = "order_status"
    if constraint:
        return _(
            "Данные в архиве нарушают правило базы данных «%(name)s». "
            "Текущие данные не изменены."
        ) % {"name": constraint}
    return _("База данных отклонила данные из архива. Текущие данные не изменены.")


def restore_backup(raw: bytes, password: str = "") -> dict:
    """Replace all data with the content of the archive. Returns ``{table: row count}``.

    Everything is checked and converted in memory first; the database is touched only after
    that, inside one transaction.
    """
    _manifest, data = read_archive(raw, password)
    instances = {
        model: [
            _row_to_instance(model, row, index)
            for index, row in enumerate(data[table_name(model)], start=1)
        ]
        for model in MODELS
    }
    settings_rows = data.get(SETTINGS_KEY) or []
    settings_instance = (
        _row_to_instance(Preferences, settings_rows[0], 1) if settings_rows else None
    )
    if settings_instance is not None and "language" not in settings_rows[0]:
        # An archive made before the language setting existed says nothing about it: keep the
        # language the person uses now instead of resetting the interface to the default one.
        current = Preferences.objects.filter(pk=settings_instance.pk).values_list("language", flat=True)
        settings_instance.language = next(iter(current), settings_instance.language)
    try:
        with transaction.atomic():
            _wipe_tables()
            for model in MODELS:
                model.objects.bulk_create(instances[model], batch_size=BATCH_SIZE)
                if model is OrderItem:
                    # the items trigger has just recalculated planned_at: write the exported dates back
                    orders = [o for o in instances[Order] if o.planned_at is not None]
                    Order.objects.bulk_update(orders, ["planned_at"], batch_size=BATCH_SIZE)
            if settings_instance is not None:
                settings_instance.save()
            _reset_sequences()
            connection.check_constraints()
    except DatabaseError as exc:
        raise BackupError(_database_message(exc)) from exc
    return {table_name(model): len(instances[model]) for model in MODELS}
