"""Backup format, export and import.

A backup is one binary file of the application (``*.sebak``): the signature ``MAGIC`` followed by
a zlib-compressed JSON document ``{"manifest": {...}, "data": {table name: [row, ...]}}``. It is
NOT encrypted: compression only makes it unreadable at a glance.

The password hash of the owner is **not** part of the backup: only the data tables and the
settings are exported.

Why not ``dumpdata``: Django's JSON encoder cuts times to milliseconds, so a restored
``planned_at`` could differ from the original.  Here every field is written by one small codec
(``_encode`` / ``_decode``); a new model field is exported automatically.

Two import modes, each in ONE transaction (a bad file leaves the current data untouched):

* "replace": the six tables are emptied and filled from the file;
* "merge":   the content of the file is added to the current data.  A client with the same phone
  and a service with the same name are the same record; an order or archive record that is already
  there (all its values and lines equal) is not added twice.  The current settings stay.

Triggers and import: the trigger on ``order_items`` recalculates ``planned_at`` of an order every
time an item is inserted, which would overwrite a planned date typed by hand.  So the import first
inserts everything and then writes the exported ``planned_at`` back with one more UPDATE.
"""

import json
import zlib
from collections import Counter
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal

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
FORMAT_VERSION = 2
MAGIC = b"SEBACKUP\x00\x02"
MODE_REPLACE = "replace"
MODE_MERGE = "merge"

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


class BackupError(Exception):
    """The archive cannot be used. The message is meant for the person and is in Russian."""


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
            raise ValidationError(_("продолжительность должна быть целым числом микросекунд"))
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
            _("Таблица «%(table)s», запись %(n)s: ожидался объект")
            % {"table": table_name(model), "n": index}
        )
    pk_name = model._meta.pk.attname
    if pk_name not in row:
        raise BackupError(
            _("Таблица «%(table)s», запись %(n)s: нет поля «%(field)s»")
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
                _("Таблица «%(table)s», запись %(n)s, поле «%(field)s»: %(why)s")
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
        raise BackupError(_("В описании архива нет сведений о версии базы данных"))
    known = MigrationLoader(None).graph.nodes
    for app, name in schema.items():
        if (app, name) not in known:
            raise BackupError(
                _(
                    "Архив создан более новой версией приложения (неизвестная миграция "
                    "%(app)s.%(name)s). Обновите приложение и повторите"
                )
                % {"app": app, "name": name}
            )


# ---------------------------------------------------------------- export

def current_counts() -> dict:
    return {table_name(model): model.objects.count() for model in MODELS}


def build_backup() -> bytes:
    """Return the bytes of a backup file."""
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
    return _pack(manifest, data)


def _pack(manifest: dict, data: dict) -> bytes:
    document = {"manifest": manifest, "data": data}
    text = json.dumps(document, ensure_ascii=False, separators=(",", ":"))
    return MAGIC + zlib.compress(text.encode("utf-8"), 9)


# ---------------------------------------------------------------- reading a file

def read_archive(raw: bytes):
    """Open a backup file and return ``(manifest, data)``; nothing is written to the database."""
    if not raw.startswith(MAGIC):
        raise BackupError(_("Это не файл резервной копии этого приложения"))
    unpacker = zlib.decompressobj()
    try:
        # never more than the limit is unpacked (a "zip bomb" guard)
        content = unpacker.decompress(raw[len(MAGIC):], MAX_UNPACKED_BYTES + 1)
    except zlib.error as exc:
        raise BackupError(_("Файл резервной копии повреждён")) from exc
    if len(content) > MAX_UNPACKED_BYTES:
        raise BackupError(_("Файл слишком большой после распаковки"))
    if not unpacker.eof:
        raise BackupError(_("Файл резервной копии повреждён"))
    try:
        document = json.loads(content.decode("utf-8"))
        manifest, data = document["manifest"], document["data"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise BackupError(_("Файл резервной копии повреждён")) from exc

    _check_manifest(manifest)
    if not isinstance(data, dict):
        raise BackupError(_("Файл данных имеет неверную структуру"))
    for model in MODELS:
        if not isinstance(data.get(table_name(model)), list):
            raise BackupError(
                _("В архиве нет таблицы «%(table)s»") % {"table": table_name(model)}
            )
    if SETTINGS_KEY in data and (
        not isinstance(data[SETTINGS_KEY], list) or len(data[SETTINGS_KEY]) > 1
    ):
        raise BackupError(_("Настройки в архиве записаны неверно"))
    return manifest, data


def _check_manifest(manifest):
    if not isinstance(manifest, dict) or manifest.get("app") != APP_ID:
        raise BackupError(_("Это не резервная копия приложения «Учёт заказов»"))
    version = manifest.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise BackupError(_("В архиве не указана версия формата"))
    if version > FORMAT_VERSION:
        raise BackupError(
            _("Архив создан более новой версией приложения (формат %(v)s). Обновите приложение")
            % {"v": version}
        )
    if version < 1:
        raise BackupError(_("Неизвестная версия формата архива"))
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
            "Текущие данные не изменены"
        ) % {"name": constraint}
    return _("База данных отклонила данные из архива. Текущие данные не изменены")


def _signature(instance, items, item_fields):
    values = tuple(getattr(instance, f.attname) for f in _fields(type(instance)) if not f.primary_key)
    lines = sorted(tuple(getattr(item, name) for name in item_fields) for item in items)
    return values, tuple(lines)


def _grouped(items, key):
    groups = {}
    for item in items:
        groups.setdefault(getattr(item, key), []).append(item)
    return groups


def _merge(instances) -> dict:
    """Add the records of the file to the current data. Returns ``{table: added rows}``."""
    added = Counter({table_name(model): 0 for model in MODELS})
    ids = {Service: {}, Client: {}}
    for model, key in ((Service, "name"), (Client, "phone")):
        for record in instances[model]:
            old_id = record.pk
            current = model.objects.filter(**{key: getattr(record, key)}).first()
            if current is None:
                record.pk = None
                record.save(force_insert=True)
                added[table_name(model)] += 1
                current = record
            elif model is Client and record.name and not current.name:
                current.name = record.name
                current.save(update_fields=["name"])
            ids[model][old_id] = current.pk

    specs = (
        (Order, OrderItem, "order_id", ("service_id", "quantity", "unit_price")),
        (ArchivedOrder, ArchivedOrderItem, "archived_order_id", ("service_name", "quantity", "unit_price")),
    )
    for model, item_model, parent, item_fields in specs:
        current_items = _grouped(item_model.objects.all(), parent)
        present = Counter(
            _signature(record, current_items.get(record.pk, []), item_fields)
            for record in model.objects.all()
        )
        new_items = _grouped(instances[item_model], parent)
        for record in instances[model]:
            items = new_items.get(record.pk, [])
            if model is Order:
                try:
                    record.client_id = ids[Client][record.client_id]
                    for item in items:
                        item.service_id = ids[Service][item.service_id]
                except KeyError as exc:
                    raise BackupError(_("Файл резервной копии повреждён")) from exc
            signature = _signature(record, items, item_fields)
            if present[signature]:
                present[signature] -= 1
                continue
            planned = record.planned_at
            record.pk = None
            model.objects.bulk_create([record])
            for item in items:
                item.pk = None
                setattr(item, parent, record.pk)
            item_model.objects.bulk_create(items, batch_size=BATCH_SIZE)
            if model is Order and planned is not None:
                Order.objects.filter(pk=record.pk).update(planned_at=planned)
            added[table_name(model)] += 1
            added[table_name(item_model)] += len(items)
    return dict(added)


def restore_backup(raw: bytes, mode: str = MODE_REPLACE) -> dict:
    """Replace the data with, or add to it, the content of the file. Returns ``{table: row count}``.

    Everything is checked and converted in memory first; the database is touched only after
    that, inside one transaction.
    """
    _manifest, data = read_archive(raw)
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
    if settings_instance is not None and "theme" not in settings_rows[0]:
        # the same for an archive made before there was a choice of theme
        current = Preferences.objects.filter(pk=settings_instance.pk).values_list("theme", flat=True)
        settings_instance.theme = next(iter(current), settings_instance.theme)
    if settings_instance is not None and "language" not in settings_rows[0]:
        # An archive made before the language setting existed says nothing about it: keep the
        # language the person uses now instead of resetting the interface to the default one.
        current = Preferences.objects.filter(pk=settings_instance.pk).values_list("language", flat=True)
        settings_instance.language = next(iter(current), settings_instance.language)
    if settings_instance is not None:
        # an archive of an earlier version: the old sign of the ruble and the removed deletion rules
        if settings_instance.currency_symbol == "Br":
            settings_instance.currency_symbol = "Б"
        for name in ("completed_order_rule", "canceled_order_rule", "client_rule"):
            setattr(settings_instance, name, Preferences.Rule.ASK)
    try:
        with transaction.atomic():
            if mode == MODE_MERGE:
                added = _merge(instances)
                connection.check_constraints()
                return added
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
