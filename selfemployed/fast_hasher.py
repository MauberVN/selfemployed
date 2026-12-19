"""PBKDF2 with few iterations, used ONLY while running the tests (see settings.py).

The algorithm and the stored format are the same ("pbkdf2_sha256$..."); only the work factor is
lower, so that hundreds of tests that create users and log in do not spend minutes on hashing.
"""

from django.contrib.auth.hashers import PBKDF2PasswordHasher


class FastPBKDF2PasswordHasher(PBKDF2PasswordHasher):
    iterations = 1000
