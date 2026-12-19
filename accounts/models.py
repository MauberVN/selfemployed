"""Security data of the single owner (stage 6, part 2).

Two small tables, both OUTSIDE the backup archive (a backup never contains hashes):

* ``owner_security``  - ONE row (``CHECK (id = 1)``): the hash of the code phrase and the moment
  it was set.  An empty hash means "no phrase yet".
* ``attempt_counters`` - one row per guarded action (``login``, ``recovery``): how many attempts
  were made and until when new attempts are refused.  It lives in the database, not in the
  session or in memory, so that clearing cookies or restarting the server does not reset it.
"""

from django.db import models
from django.db.models import Q


class OwnerSecurity(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    # Hash (PBKDF2, like the password) of the NORMALIZED phrase; "" while there is no phrase.
    passphrase_hash = models.CharField(max_length=256, blank=True, default="")
    passphrase_set_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "owner_security"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="owner_security_single_row"),
            # "no phrase" and "no date" go together, "phrase" and "date" go together
            models.CheckConstraint(
                condition=(Q(passphrase_hash="") & Q(passphrase_set_at__isnull=True))
                | (~Q(passphrase_hash="") & Q(passphrase_set_at__isnull=False)),
                name="owner_security_phrase_has_date",
            ),
        ]

    def __str__(self):
        return "OwnerSecurity"

    def save(self, *args, **kwargs):
        self.id = 1
        # always "update, and insert only if the row is missing": never a second INSERT of id 1
        self._state.adding = False
        kwargs.pop("force_insert", None)
        super().save(*args, **kwargs)


class AttemptCounter(models.Model):
    LOGIN = "login"
    RECOVERY = "recovery"

    channel = models.CharField(max_length=16, primary_key=True)
    # attempts since the last success (an attempt is counted when it STARTS, see throttle.py)
    attempts = models.PositiveIntegerField(default=0)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "attempt_counters"
        constraints = [
            models.CheckConstraint(
                condition=Q(channel__in=["login", "recovery"]), name="attempt_counters_channel_valid"
            ),
        ]

    def __str__(self):
        return f"{self.channel}: {self.attempts}"
