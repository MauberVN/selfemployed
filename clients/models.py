from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

# Normalized phone (E.164): "+375" followed by 9 digits, 13 characters in total.
PHONE_REGEX = r"^\+375[0-9]{9}$"


class Client(models.Model):
    phone = models.CharField(
        _("телефон"),
        max_length=13,
        unique=True,
        validators=[RegexValidator(PHONE_REGEX, _("Телефон: «+375» и ещё 9 цифр."))],
        help_text=_("Формат +375XXXXXXXXX."),
    )
    name = models.CharField(_("имя"), max_length=150, blank=True, default="")

    class Meta:
        db_table = "clients"
        verbose_name = _("клиент")
        verbose_name_plural = _("клиенты")
        ordering = ["phone"]
        constraints = [
            models.CheckConstraint(
                condition=Q(phone__regex=PHONE_REGEX),
                name="clients_phone_format",
            ),
        ]

    def __str__(self) -> str:
        return self.name or self.phone
