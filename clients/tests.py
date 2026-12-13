from django.db import DataError, IntegrityError, transaction
from django.test import TestCase

from .models import Client


class ClientConstraintTests(TestCase):
    def test_valid_client_is_saved(self):
        client = Client.objects.create(phone="+375291234567", name="Иван")
        self.assertEqual(str(client), "Иван")

    def test_name_is_optional_and_phone_is_shown_instead(self):
        client = Client.objects.create(phone="+375291234567")
        self.assertEqual(client.name, "")
        self.assertEqual(str(client), "+375291234567")

    def test_phone_must_be_unique(self):
        Client.objects.create(phone="+375291234567")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Client.objects.create(phone="+375291234567")

    def test_phone_format_is_checked_by_the_database(self):
        bad_phones = ["", "123", "375291234567", "80291234567", "+37529123456", "+37529123456a"]
        for phone in bad_phones:
            with self.subTest(phone=phone):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Client.objects.create(phone=phone)

    def test_phone_longer_than_thirteen_characters_is_rejected(self):
        with self.assertRaises(DataError), transaction.atomic():
            Client.objects.create(phone="+3752912345678")
