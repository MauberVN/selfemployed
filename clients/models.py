from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from .phone import PHONE_REGEX



class Client(models.Model):
    phone = models.CharField(
        _("телефон"),
        max_length=13,
        unique=True,
        validators=[RegexValidator(PHONE_REGEX, _("Телефон: «+», код страны и номер."))],
        help_text=_("Формат: «+», код страны и номер без пробелов."),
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
