"""The code phrase: normalization, requirements, storage (accounts/passphrase.py)."""

from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from . import passphrase
from .models import OwnerSecurity

GOOD = "тихая река медленно течёт"


def messages_of(phrase, **kwargs):
    try:
        passphrase.validate(phrase, **kwargs)
    except ValidationError as error:
        return error.messages
    return []


class NormalizeTests(SimpleTestCase):
    def test_case_and_spaces_do_not_matter(self):
        self.assertEqual(passphrase.normalize("  Тихая   РЕКА\tмедленно\nтечёт "), GOOD)

    def test_non_breaking_and_full_width_forms_are_unified(self):
        self.assertEqual(passphrase.normalize("тихая\u00a0река"), "тихая река")
        self.assertEqual(passphrase.normalize("ＡＢＣ ｄｅｆ"), "abc def")  # NFKC

    def test_every_letter_still_matters(self):
        self.assertNotEqual(passphrase.normalize("тихая река"), passphrase.normalize("тихая рекa"))  # latin a

    def test_empty(self):
        self.assertEqual(passphrase.normalize(""), "")
        self.assertEqual(passphrase.normalize("   "), "")


class ValidateTests(SimpleTestCase):
    def test_good_phrase(self):
        self.assertEqual(messages_of(GOOD), [])
        # three words but only 15 characters: the length requirement is separate from the words
        self.assertEqual(
            messages_of("три слова здесь"),
            ["Фраза слишком короткая: нужно не менее 16 символов, сейчас 15."],
        )

    def test_boundaries_words_and_length(self):
        # 3 distinct words, exactly 16 characters after normalization: allowed
        self.assertEqual(passphrase.MIN_LENGTH, 16)
        sixteen = "aaaaa bbbbb cccc"
        self.assertEqual(len(sixteen), 16)
        self.assertEqual(messages_of(sixteen), [])
        # one character less: refused
        self.assertTrue(messages_of("aaaaa bbbbb ccc"))

    def test_too_few_words(self):
        errors = messages_of("очень-длинное-слово и ещё одно-длинное")
        self.assertEqual(errors, [])  # 3 words is enough
        errors = messages_of("очень длинная-фраза-без-пробелов")
        self.assertTrue(any("не менее чем из 3 слов" in text for text in errors))

    def test_repeated_words_do_not_count(self):
        errors = messages_of("да да да да да да да да")
        self.assertTrue(any("разных слов" in text for text in errors))
        # the same words in another case are the same words
        self.assertTrue(messages_of("Да да ДА да да да да да"))

    def test_too_short_says_how_short(self):
        errors = messages_of("я бы не")
        self.assertTrue(any("не менее 16 символов, сейчас 7" in text for text in errors))

    def test_too_long(self):
        long_phrase = " ".join(["слово"] * 40)  # 40 * 5 + 39 = 239
        self.assertTrue(any("слишком длинная" in text for text in messages_of(long_phrase)))

    def test_empty_phrase(self):
        self.assertTrue(messages_of(""))

    def test_must_differ_from_the_plain_password(self):
        password = "Silver Lake Morning 2026"
        self.assertEqual(messages_of("silver lake morning 2026", password=None), [])  # nothing to compare
        for typed in ("silver lake morning 2026", "SILVER   LAKE morning 2026"):
            with self.subTest(typed=typed):
                errors = messages_of(typed, password=password)
                self.assertEqual(errors, ["Кодовая фраза не должна совпадать с паролем."])

    def test_must_differ_from_the_password_hash(self):
        password = "silver lake morning 2026"
        hashed = make_password(password)
        self.assertEqual(
            messages_of(password, password_hash=hashed), ["Кодовая фраза не должна совпадать с паролем."]
        )
        self.assertEqual(messages_of(GOOD, password_hash=hashed), [])

    def test_a_different_phrase_is_fine(self):
        self.assertEqual(messages_of(GOOD, password="river-stone-2026"), [])


class StorageTests(TestCase):
    def test_no_phrase_at_first(self):
        self.assertFalse(passphrase.has_passphrase())
        self.assertFalse(passphrase.verify(GOOD))
        self.assertIsNone(passphrase.passphrase_set_at())
        self.assertFalse(passphrase.equals_password("anything"))

    def test_only_a_hash_of_the_normalized_phrase_is_stored(self):
        before = timezone.now()
        passphrase.set_passphrase("  Тихая РЕКА медленно течёт ")
        row = OwnerSecurity.objects.get()
        self.assertTrue(row.passphrase_hash.startswith("pbkdf2_sha256$"))
        for text in (GOOD, "Тихая", "река"):
            self.assertNotIn(text, row.passphrase_hash)
        self.assertGreaterEqual(row.passphrase_set_at, before)
        self.assertEqual(row.id, 1)

    def test_verify_ignores_case_and_spacing_but_not_letters(self):
        passphrase.set_passphrase(GOOD)
        self.assertTrue(passphrase.verify(GOOD))
        self.assertTrue(passphrase.verify("  ТИХАЯ  река Медленно\u00a0течёт"))
        self.assertFalse(passphrase.verify("тихая река медленно течет"))  # е instead of ё
        self.assertFalse(passphrase.verify(""))

    def test_a_new_phrase_replaces_the_old_one(self):
        passphrase.set_passphrase(GOOD)
        passphrase.set_passphrase("медный чайник на столе")
        self.assertFalse(passphrase.verify(GOOD))
        self.assertTrue(passphrase.verify("медный чайник на столе"))
        self.assertEqual(OwnerSecurity.objects.count(), 1)

    def test_clear(self):
        passphrase.set_passphrase(GOOD)
        passphrase.clear_passphrase()
        self.assertFalse(passphrase.has_passphrase())
        self.assertFalse(passphrase.verify(GOOD))
        self.assertIsNone(passphrase.passphrase_set_at())

    def test_the_password_must_not_be_the_phrase(self):
        passphrase.set_passphrase(GOOD)
        self.assertTrue(passphrase.equals_password("Тихая река медленно течёт"))
        self.assertFalse(passphrase.equals_password("river-stone-2026"))

    def test_an_old_hash_is_upgraded_after_a_successful_check(self):
        hashers = [
            "django.contrib.auth.hashers.PBKDF2PasswordHasher",
            "django.contrib.auth.hashers.MD5PasswordHasher",
        ]
        with override_settings(PASSWORD_HASHERS=hashers):
            OwnerSecurity.objects.create(
                passphrase_hash=make_password(GOOD, hasher="md5"), passphrase_set_at=timezone.now()
            )
            self.assertTrue(passphrase.verify(GOOD))
            self.assertTrue(OwnerSecurity.objects.get().passphrase_hash.startswith("pbkdf2_sha256$"))
            self.assertTrue(passphrase.verify(GOOD))

    def test_a_wrong_phrase_does_not_upgrade_or_change_anything(self):
        passphrase.set_passphrase(GOOD)
        before = OwnerSecurity.objects.get().passphrase_hash
        passphrase.verify("совсем другая фраза")
        self.assertEqual(OwnerSecurity.objects.get().passphrase_hash, before)


class ConstraintTests(TestCase):
    """The database itself keeps the row consistent (CHECK constraints)."""

    def test_only_one_row(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            OwnerSecurity.objects.bulk_create([OwnerSecurity(id=2)])  # bulk_create skips save()

    def test_a_phrase_without_a_date_is_refused(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            OwnerSecurity.objects.create(passphrase_hash="x", passphrase_set_at=None)

    def test_a_date_without_a_phrase_is_refused(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            OwnerSecurity.objects.create(passphrase_hash="", passphrase_set_at=timezone.now())

    def test_save_always_writes_row_one(self):
        row = OwnerSecurity(id=5)
        row.save()
        self.assertEqual(list(OwnerSecurity.objects.values_list("id", flat=True)), [1])
