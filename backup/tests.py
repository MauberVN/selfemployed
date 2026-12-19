"""Tests of the backup format and of the export / import logic (backup/codec.py)."""

import io
import json
import zipfile
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import TestCase, TransactionTestCase

from catalog.models import Service
from clients.models import Client
from orders import services
from orders.models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem
from orders.services import OrderItemData

from . import codec

TABLES = ["services", "clients", "orders", "order_items", "archived_orders", "archived_order_items"]


def snapshot():
    """Every row of every data table, as plain dicts (including the generated column)."""
    return {
        codec.table_name(model): list(model.objects.order_by("pk").values())
        for model in codec.MODELS
    }


def repack(raw: bytes, change) -> bytes:
    """Open a plain archive, let `change(manifest, data)` edit it and pack it again."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        manifest = json.loads(archive.read(codec.MANIFEST_NAME))
        data = json.loads(archive.read(codec.DATA_NAME))
    change(manifest, data)
    return codec._pack(json.dumps(manifest).encode(), json.dumps(data).encode(), "")


class BackupTestBase(TestCase):
    """A small but varied set of data: every table, manual dates, microseconds."""

    def setUp(self):
        self.site = Service.objects.create(
            name="Сайт", price=Decimal("100.00"), estimated_duration=timedelta(hours=2)
        )
        self.fix = Service.objects.create(
            name="Правка",
            price=Decimal("10.50"),
            estimated_duration=timedelta(minutes=30, microseconds=5),
        )
        self.ivan = Client.objects.create(phone="+375291234567", name="Иван")
        self.nameless = Client.objects.create(phone="+375331112233")

        self.accepted = services.create_order(
            self.ivan,
            [OrderItemData(self.site, 2), OrderItemData(self.fix, 1, Decimal("8.00"))],
            description="Секретное описание",
        )
        # a planned date typed by hand, different from the calculated one
        self.manual_planned = self.accepted.accepted_at + timedelta(days=40, microseconds=123456)
        Order.objects.filter(pk=self.accepted.pk).update(planned_at=self.manual_planned)

        self.done = services.create_order(self.nameless, [OrderItemData(self.site, 1)])
        services.change_status(self.done.pk, "completed")
        self.canceled = services.create_order(self.ivan, [OrderItemData(self.fix, 3)])
        services.change_status(self.canceled.pk, "canceled")

        closed = services.create_order(self.ivan, [OrderItemData(self.site, 5)])
        services.change_status(closed.pk, "completed")
        services.delete_order(Order.objects.get(pk=closed.pk), archive=True)
        gone = services.create_order(self.nameless, [OrderItemData(self.fix, 2)])
        services.change_status(gone.pk, "canceled")
        services.delete_order(Order.objects.get(pk=gone.pk), archive=True)

        # an inactive service cannot be put into new orders, so it is deactivated last
        Service.objects.filter(pk=self.fix.pk).update(is_active=False)

    def unzip(self, raw):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return (
                json.loads(archive.read(codec.MANIFEST_NAME)),
                json.loads(archive.read(codec.DATA_NAME)),
            )

    def wipe_and_add_noise(self):
        """Replace the data with something else, so that a restore has real work to do."""
        for model in reversed(codec.MODELS):
            model.objects.all().delete()
        Client.objects.create(phone="+375445556677", name="Чужой")


class RoundTripTests(BackupTestBase):
    def test_restore_gives_back_every_table_exactly(self):
        before = snapshot()
        self.assertTrue(all(before[t] for t in TABLES), "the fixture must fill every table")
        raw = codec.build_backup()
        self.wipe_and_add_noise()

        counts = codec.restore_backup(raw)

        self.assertEqual(snapshot(), before)
        self.assertEqual(counts, {t: len(before[t]) for t in TABLES})

    def test_manual_planned_date_survives_the_items_trigger(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        order = Order.objects.get(pk=self.accepted.pk)
        self.assertEqual(order.planned_at, self.manual_planned)
        calculated = order.accepted_at + timedelta(hours=4, minutes=30, microseconds=5)
        self.assertNotEqual(order.planned_at, calculated)

    def test_microseconds_and_decimals_are_exact(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        self.assertEqual(
            Service.objects.get(pk=self.fix.pk).estimated_duration,
            timedelta(minutes=30, microseconds=5),
        )
        self.assertEqual(Service.objects.get(pk=self.fix.pk).price, Decimal("10.50"))
        self.assertEqual(
            OrderItem.objects.get(order=self.accepted, service=self.fix).unit_price,
            Decimal("8.00"),
        )

    def test_archive_status_is_generated_again(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        self.assertEqual(
            sorted(ArchivedOrder.objects.values_list("status", flat=True)),
            ["canceled", "completed"],
        )
        self.assertEqual(ArchivedOrderItem.objects.count(), 2)

    def test_restore_replaces_all_data(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        self.assertFalse(Client.objects.filter(name="Чужой").exists())

    def test_empty_database_round_trip(self):
        for model in reversed(codec.MODELS):
            model.objects.all().delete()
        raw = codec.build_backup()
        Client.objects.create(phone="+375445556677")
        counts = codec.restore_backup(raw)
        self.assertEqual(counts, {t: 0 for t in TABLES})
        self.assertFalse(Client.objects.exists())

    def test_sequences_continue_after_the_largest_id(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        biggest = Client.objects.order_by("-pk").first().pk
        fresh = Client.objects.create(phone="+375291110000")
        self.assertGreater(fresh.pk, biggest)
        new_order = services.create_order(fresh, [OrderItemData(self.site, 1)])
        self.assertGreater(new_order.pk, Order.objects.exclude(pk=new_order.pk).order_by("-pk")[0].pk)

    def test_triggers_still_work_after_a_restore(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        order = Order.objects.get(pk=self.accepted.pk)
        services.change_status(order.pk, "completed")
        order.refresh_from_db()
        self.assertIsNotNone(order.completed_at)
        fresh = services.create_order(self.ivan, [OrderItemData(self.site, 1)])
        self.assertEqual(fresh.planned_at, fresh.accepted_at + timedelta(hours=2))

    def test_order_description_and_dates_come_back(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        order = Order.objects.get(pk=self.accepted.pk)
        self.assertEqual(order.description, "Секретное описание")
        self.assertEqual(Order.objects.get(pk=self.done.pk).status, "completed")
        self.assertIsNotNone(Order.objects.get(pk=self.canceled.pk).canceled_at)


class ArchiveContentTests(BackupTestBase):
    def test_manifest_describes_the_archive(self):
        manifest, _data = self.unzip(codec.build_backup())
        self.assertEqual(manifest["app"], codec.APP_ID)
        self.assertEqual(manifest["format_version"], codec.FORMAT_VERSION)
        self.assertEqual(manifest["counts"]["clients"], 2)
        self.assertEqual(manifest["counts"]["archived_orders"], 2)
        self.assertEqual(set(manifest["schema"]), set(codec.DATA_APPS))
        self.assertEqual(manifest["schema"], codec.current_schema())
        created = datetime.fromisoformat(manifest["created_at"])
        self.assertLess(abs(datetime.now(dt_timezone.utc) - created), timedelta(minutes=1))

    def test_only_the_six_data_tables_and_the_settings_are_exported(self):
        _manifest, data = self.unzip(codec.build_backup())
        self.assertEqual(sorted(data), sorted([*TABLES, codec.SETTINGS_KEY]))

    def test_counts_list_only_the_data_tables(self):
        manifest, _data = self.unzip(codec.build_backup())
        self.assertEqual(sorted(manifest["counts"]), sorted(TABLES))

    def test_no_password_hash_in_the_archive(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user("owner", password="river-stone-2026")
        raw = codec.build_backup()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            text = b"".join(archive.read(n) for n in archive.namelist()).decode()
        self.assertNotIn("pbkdf2", text)
        self.assertNotIn("password", text)
        self.assertNotIn("owner", text)

    def test_generated_column_is_not_exported(self):
        _manifest, data = self.unzip(codec.build_backup())
        self.assertNotIn("status", data["archived_orders"][0])

    def test_dates_are_utc_with_full_precision(self):
        _manifest, data = self.unzip(codec.build_backup())
        row = next(r for r in data["orders"] if r["id"] == self.accepted.pk)
        self.assertTrue(row["planned_at"].endswith("+00:00"))
        self.assertEqual(
            datetime.fromisoformat(row["planned_at"]), self.manual_planned
        )
        self.assertRegex(row["planned_at"], r"\.\d{6}\+00:00$")

    def test_plain_archive_opens_with_any_zip_tool(self):
        raw = codec.build_backup()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertEqual(archive.testzip(), None)
            self.assertEqual(sorted(archive.namelist()), [codec.DATA_NAME, codec.MANIFEST_NAME])


class EncryptionTests(BackupTestBase):
    PASSWORD = "correct horse battery"

    def test_encrypted_round_trip(self):
        before = snapshot()
        raw = codec.build_backup(self.PASSWORD)
        self.wipe_and_add_noise()
        codec.restore_backup(raw, self.PASSWORD)
        self.assertEqual(snapshot(), before)

    def test_encrypted_archive_cannot_be_read_without_the_password(self):
        raw = codec.build_backup(self.PASSWORD)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            with self.assertRaises((RuntimeError, NotImplementedError)):
                archive.read(codec.DATA_NAME)  # the standard zip module cannot decrypt AES
        self.assertNotIn("Секретное".encode(), raw)
        self.assertNotIn("+375291234567".encode(), raw)

    def test_missing_password_is_asked_for(self):
        raw = codec.build_backup(self.PASSWORD)
        with self.assertRaises(codec.BackupPasswordError) as caught:
            codec.restore_backup(raw)
        self.assertIn("зашифрован", str(caught.exception))

    def test_wrong_password_is_rejected(self):
        raw = codec.build_backup(self.PASSWORD)
        self.wipe_and_add_noise()
        with self.assertRaises(codec.BackupPasswordError):
            codec.restore_backup(raw, "not the password")
        self.assertTrue(Client.objects.filter(name="Чужой").exists(), "data must stay as it was")

    def test_password_for_a_plain_archive_is_ignored(self):
        raw = codec.build_backup()
        self.wipe_and_add_noise()
        codec.restore_backup(raw, "anything")
        self.assertEqual(Client.objects.count(), 2)

    def test_non_ascii_password(self):
        raw = codec.build_backup("пароль-№1-долгий")
        self.wipe_and_add_noise()
        codec.restore_backup(raw, "пароль-№1-долгий")
        self.assertEqual(Client.objects.count(), 2)

    def test_corrupted_encrypted_archive_is_reported(self):
        raw = bytearray(codec.build_backup(self.PASSWORD))
        middle = len(raw) // 2
        raw[middle] ^= 0xFF
        with self.assertRaises(codec.BackupError):
            codec.restore_backup(bytes(raw), self.PASSWORD)


class RejectedArchiveTests(BackupTestBase):
    """A bad archive must raise BackupError and leave the current data exactly as it was."""

    def assertRejected(self, raw, password="", text=None):
        before = snapshot()
        with self.assertRaises(codec.BackupError) as caught:
            codec.restore_backup(raw, password)
        if text:
            self.assertIn(text, str(caught.exception))
        self.assertEqual(snapshot(), before)

    def test_not_a_zip(self):
        self.assertRejected(b"this is not a zip file", text="не архив")

    def test_empty_file(self):
        self.assertRejected(b"", text="не архив")

    def test_wrong_application(self):
        raw = repack(codec.build_backup(), lambda m, d: m.update(app="something-else"))
        self.assertRejected(raw, text="не резервная копия")

    def test_newer_format_version(self):
        raw = repack(codec.build_backup(), lambda m, d: m.update(format_version=99))
        self.assertRejected(raw, text="более новой версией")

    def test_unknown_format_version_zero(self):
        raw = repack(codec.build_backup(), lambda m, d: m.update(format_version=0))
        self.assertRejected(raw, text="Неизвестная версия")

    def test_format_version_must_be_a_number(self):
        raw = repack(codec.build_backup(), lambda m, d: m.update(format_version="1"))
        self.assertRejected(raw, text="версия формата")

    def test_newer_migration(self):
        raw = repack(
            codec.build_backup(), lambda m, d: m["schema"].update(orders="9999_from_the_future")
        )
        self.assertRejected(raw, text="9999_from_the_future")

    def test_missing_schema(self):
        raw = repack(codec.build_backup(), lambda m, d: m.pop("schema"))
        self.assertRejected(raw, text="версии базы данных")

    def test_missing_table(self):
        raw = repack(codec.build_backup(), lambda m, d: d.pop("order_items"))
        self.assertRejected(raw, text="order_items")

    def test_table_is_not_a_list(self):
        raw = repack(codec.build_backup(), lambda m, d: d.update(clients={"a": 1}))
        self.assertRejected(raw, text="clients")

    def test_missing_file_inside(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(codec.MANIFEST_NAME, "{}")
        self.assertRejected(buffer.getvalue(), text="ровно два файла")

    def test_extra_file_inside(self):
        raw = codec.build_backup()
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as source, zipfile.ZipFile(buffer, "w") as target:
            for name in source.namelist():
                target.writestr(name, source.read(name))
            target.writestr("../../evil.txt", "x")
        self.assertRejected(buffer.getvalue(), text="ровно два файла")

    def test_invalid_json(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(codec.MANIFEST_NAME, "{not json")
            archive.writestr(codec.DATA_NAME, "{}")
        self.assertRejected(buffer.getvalue(), text="не JSON")

    def test_data_is_not_an_object(self):
        buffer = io.BytesIO()
        manifest = {"app": codec.APP_ID, "format_version": 1, "schema": codec.current_schema()}
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(codec.MANIFEST_NAME, json.dumps(manifest))
            archive.writestr(codec.DATA_NAME, "[1, 2]")
        self.assertRejected(buffer.getvalue(), text="структуру")

    def test_unpacked_size_limit(self):
        raw = codec.build_backup()
        with mock.patch.object(codec, "MAX_UNPACKED_BYTES", 100):
            self.assertRejected(raw, text="слишком большой")

    def test_bad_date_names_the_record(self):
        def change(manifest, data):
            data["orders"][0]["accepted_at"] = "yesterday"

        raw = repack(codec.build_backup(), change)
        self.assertRejected(raw, text="«orders», запись 1, поле «accepted_at»")

    def test_date_without_time_zone(self):
        def change(manifest, data):
            data["orders"][0]["accepted_at"] = "2026-12-01T10:00:00"

        self.assertRejected(repack(codec.build_backup(), change), text="часового пояса")

    def test_null_in_a_required_field(self):
        def change(manifest, data):
            data["clients"][0]["phone"] = None

        self.assertRejected(repack(codec.build_backup(), change), text="не может быть пустым")

    def test_row_is_not_an_object(self):
        raw = repack(codec.build_backup(), lambda m, d: d["clients"].append(5))
        self.assertRejected(raw, text="ожидался объект")

    def test_row_without_id(self):
        raw = repack(codec.build_backup(), lambda m, d: d["clients"][0].pop("id"))
        self.assertRejected(raw, text="нет поля «id»")

    def test_duration_must_be_an_integer(self):
        def change(manifest, data):
            data["services"][0]["estimated_duration"] = "2 hours"

        self.assertRejected(repack(codec.build_backup(), change), text="микросекунд")

    def test_nested_value_is_rejected(self):
        def change(manifest, data):
            data["clients"][0]["name"] = {"a": 1}

        self.assertRejected(repack(codec.build_backup(), change), text="недопустимое")


class DatabaseRulesDuringRestoreTests(BackupTestBase):
    """The database constraints still guard the import; a failure rolls everything back."""

    def assertRolledBack(self, raw, constraint):
        before = snapshot()
        with self.assertRaises(codec.BackupError) as caught:
            codec.restore_backup(raw)
        self.assertIn(constraint, str(caught.exception))
        self.assertIn("не изменены", str(caught.exception))
        self.assertEqual(snapshot(), before)

    def test_duplicate_phone(self):
        def change(manifest, data):
            data["clients"][1]["phone"] = data["clients"][0]["phone"]

        self.assertRolledBack(repack(codec.build_backup(), change), "clients_phone")

    def test_planned_date_before_accepted(self):
        def change(manifest, data):
            row = data["orders"][0]
            row["planned_at"] = "2000-01-01T00:00:00+00:00"

        self.assertRolledBack(
            repack(codec.build_backup(), change), "orders_planned_not_before_accepted"
        )

    def test_status_and_dates_must_agree(self):
        def change(manifest, data):
            row = next(r for r in data["orders"] if r["status"] == "accepted")
            row["status"] = "bogus"

        self.assertRolledBack(repack(codec.build_backup(), change), "orders_status_valid")

    def test_dangling_foreign_key(self):
        def change(manifest, data):
            data["order_items"][0]["order_id"] = 999999

        raw = repack(codec.build_backup(), change)
        before = snapshot()
        with self.assertRaises(codec.BackupError):
            codec.restore_backup(raw)
        self.assertEqual(snapshot(), before)

    def test_zero_quantity(self):
        def change(manifest, data):
            data["order_items"][0]["quantity"] = 0

        self.assertRolledBack(repack(codec.build_backup(), change), "order_items_quantity")

    def test_two_closing_dates_in_the_archive(self):
        def change(manifest, data):
            row = data["archived_orders"][0]
            row["completed_at"] = row["canceled_at"] = "2030-01-01T00:00:00+00:00"

        self.assertRolledBack(
            repack(codec.build_backup(), change), "archived_orders_exactly_one_closing_date"
        )


class CompatibilityTests(BackupTestBase):
    def test_unknown_fields_are_ignored(self):
        def change(manifest, data):
            data["clients"][0]["nickname"] = "из будущего"

        raw = repack(codec.build_backup(), change)
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        self.assertEqual(Client.objects.count(), 2)

    def test_missing_optional_fields_use_defaults(self):
        def change(manifest, data):
            for row in data["orders"]:
                row.pop("description")
            for row in data["services"]:
                row.pop("is_active")

        raw = repack(codec.build_backup(), change)
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        self.assertEqual(Order.objects.get(pk=self.accepted.pk).description, "")
        self.assertTrue(Service.objects.get(pk=self.fix.pk).is_active)

    def test_missing_planned_date_is_calculated_by_the_trigger(self):
        def change(manifest, data):
            for row in data["orders"]:
                row.pop("planned_at")

        raw = repack(codec.build_backup(), change)
        self.wipe_and_add_noise()
        codec.restore_backup(raw)
        order = Order.objects.get(pk=self.accepted.pk)
        self.assertEqual(order.planned_at, order.accepted_at + timedelta(hours=4, minutes=30, microseconds=5))

    def test_current_counts(self):
        counts = codec.current_counts()
        self.assertEqual(counts["clients"], 2)
        self.assertEqual(counts["services"], 2)
        self.assertEqual(counts["archived_orders"], 2)

    def test_batches_larger_than_one_batch(self):
        with mock.patch.object(codec, "BATCH_SIZE", 2):
            raw = codec.build_backup()
            before = snapshot()
            self.wipe_and_add_noise()
            codec.restore_backup(raw)
        self.assertEqual(snapshot(), before)

    def test_transaction_isolation_is_not_changed_inside_a_transaction(self):
        # inside the test transaction build_backup must not try to switch the isolation level
        self.assertTrue(connection.in_atomic_block)
        codec.build_backup()


class OutsideTransactionTests(TransactionTestCase):
    """The way the pages use the code: no surrounding transaction (TestCase always has one)."""

    def make_data(self):
        service = Service.objects.create(
            name="Сайт", price=Decimal("100.00"), estimated_duration=timedelta(hours=2)
        )
        client = Client.objects.create(phone="+375291234567", name="Иван")
        order = services.create_order(client, [OrderItemData(service, 2)], description="x")
        planned = order.accepted_at + timedelta(days=9, microseconds=7)
        Order.objects.filter(pk=order.pk).update(planned_at=planned)
        return order, planned

    def test_export_and_import_without_an_outer_transaction(self):
        self.assertFalse(connection.in_atomic_block)
        order, planned = self.make_data()
        before = snapshot()
        raw = codec.build_backup("secret-password")
        Client.objects.create(phone="+375445556677")
        codec.restore_backup(raw, "secret-password")
        self.assertEqual(snapshot(), before)
        self.assertEqual(Order.objects.get(pk=order.pk).planned_at, planned)

    def test_failed_import_rolls_back_a_real_transaction(self):
        self.make_data()
        raw = repack(
            codec.build_backup(), lambda m, d: d["clients"].append(dict(d["clients"][0], id=77))
        )
        before = snapshot()
        with self.assertRaises(codec.BackupError) as caught:
            codec.restore_backup(raw)
        self.assertIn("clients_phone", str(caught.exception))
        self.assertEqual(snapshot(), before)
        self.assertEqual(Client.objects.count(), 1)


class SettingsInBackupTests(BackupTestBase):
    """The settings row (stage 6) travels with the data."""

    def change_settings(self):
        from preferences.models import Preferences

        Preferences.objects.filter(pk=1).update(
            completed_order_rule="archive",
            client_rule="discard",
            currency_symbol="€",
            currency_position="before",
            decimal_separator="point",
            session_timeout_minutes=120,
        )
        return Preferences.objects.get(pk=1)

    def test_the_settings_row_is_in_the_archive(self):
        self.change_settings()
        with zipfile.ZipFile(io.BytesIO(codec.build_backup())) as archive:
            data = json.loads(archive.read(codec.DATA_NAME))
        (row,) = data[codec.SETTINGS_KEY]
        self.assertEqual(row["id"], 1)
        self.assertEqual(row["currency_symbol"], "€")
        self.assertEqual(row["session_timeout_minutes"], 120)

    def test_restore_brings_the_settings_back(self):
        from preferences.models import Preferences

        expected = self.change_settings()
        raw = codec.build_backup()
        Preferences.objects.filter(pk=1).update(
            completed_order_rule="ask", client_rule="ask", currency_symbol="Br",
            currency_position="after", decimal_separator="comma", session_timeout_minutes=30,
        )
        codec.restore_backup(raw)
        restored = Preferences.objects.get(pk=1)
        for field in ["completed_order_rule", "client_rule", "currency_symbol", "currency_position",
                      "decimal_separator", "session_timeout_minutes"]:
            self.assertEqual(getattr(restored, field), getattr(expected, field), field)
        self.assertEqual(Preferences.objects.count(), 1)

    def test_an_older_archive_without_settings_leaves_them_alone(self):
        from preferences.models import Preferences

        raw = repack(codec.build_backup(), lambda manifest, data: data.pop(codec.SETTINGS_KEY))
        self.change_settings()
        codec.restore_backup(raw)
        self.assertEqual(Preferences.objects.get(pk=1).currency_symbol, "€")

    def test_bad_settings_roll_everything_back(self):
        from preferences.models import Preferences

        raw = codec.build_backup()
        raw = repack(raw, lambda manifest, data: data[codec.SETTINGS_KEY][0].update(client_rule="later"))
        before = snapshot()
        Order.objects.all().delete()
        with self.assertRaises(codec.BackupError):
            codec.restore_backup(raw)
        self.assertEqual(Order.objects.count(), 0)  # the failed import changed nothing
        self.assertEqual(Preferences.objects.get(pk=1).client_rule, "ask")
        self.assertNotEqual(before["orders"], [])

    def test_two_settings_rows_are_refused(self):
        raw = repack(
            codec.build_backup(),
            lambda manifest, data: data[codec.SETTINGS_KEY].append(dict(data[codec.SETTINGS_KEY][0])),
        )
        with self.assertRaises(codec.BackupError):
            codec.restore_backup(raw)

    def test_settings_must_be_a_list(self):
        raw = repack(codec.build_backup(), lambda manifest, data: data.update({codec.SETTINGS_KEY: {"id": 1}}))
        with self.assertRaises(codec.BackupError):
            codec.restore_backup(raw)


class SecretsAreNotInBackupsTests(TestCase):
    """A backup never contains a hash: not of the password, not of the code phrase."""

    def setUp(self):
        from django.contrib.auth import get_user_model

        from accounts import passphrase, throttle

        self.owner = get_user_model().objects.create_user("owner", password="river-stone-2026")
        passphrase.set_passphrase("тихая река медленно течёт")
        with self.assertRaises(throttle.Wrong):
            throttle.attempt(throttle.LOGIN, lambda: False)
        self.passphrase = passphrase

    def archive_text(self):
        raw = codec.build_backup()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return "\n".join(archive.read(name).decode() for name in archive.namelist())

    def test_no_hash_and_no_security_table_in_the_archive(self):
        from accounts.models import OwnerSecurity

        text = self.archive_text()
        for secret in (self.owner.password, OwnerSecurity.objects.get().passphrase_hash, "pbkdf2_sha256"):
            self.assertNotIn(secret, text)
        for name in ("owner_security", "attempt_counters", "passphrase", "attempts"):
            self.assertNotIn(name, text)

    def test_restoring_leaves_the_phrase_and_the_password_alone(self):
        raw = codec.build_backup()
        codec.restore_backup(raw)
        self.assertTrue(self.passphrase.verify("тихая река медленно течёт"))
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password("river-stone-2026"))
