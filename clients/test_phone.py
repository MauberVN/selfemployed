from django.test import SimpleTestCase

from .phone import InvalidPhoneError, normalize_phone


class NormalizePhoneTests(SimpleTestCase):
    def test_accepted_forms(self):
        forms = [
            "+375291234567",
            "+375 29 123-45-67",
            "+375 (29) 123-45-67",
            "375291234567",
            "8 029 123-45-67",
            "80291234567",
            "029 123 45 67",
            "0291234567",
            "29 123-45-67",
            "291234567",
            "  +375-29-123-45-67 ",
        ]
        for raw in forms:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_phone(raw), "+375291234567")

    def test_rejected_forms(self):
        for raw in ["", "abc", "123", "+1 202 555-01-23", "+375 29 123-45-6", "+375 29 123-45-678", "8 29 123-45-67"]:
            with self.subTest(raw=raw):
                with self.assertRaises(InvalidPhoneError):
                    normalize_phone(raw)

    def test_none(self):
        with self.assertRaises(InvalidPhoneError):
            normalize_phone(None)


class CountryCodeTests(SimpleTestCase):
    def test_a_national_number_takes_the_chosen_code(self):
        self.assertEqual(normalize_phone("912 345-67-89", "7"), "+79123456789")
        self.assertEqual(normalize_phone("8 912 345-67-89", "7"), "+79123456789")
        self.assertEqual(normalize_phone("067 123 45 67", "380"), "+380671234567")

    def test_a_number_with_plus_names_its_own_country(self):
        self.assertEqual(normalize_phone("+48 601 234 567", "375"), "+48601234567")
