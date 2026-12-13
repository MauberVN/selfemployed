from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

# Normalized phone: country code 375 followed by 9 digits (12 digits in total).
PHONE_REGEX = r"^375[0-9]{9}$"


class Client(models.Model):
    phone = models.CharField(
        "телефон",
        max_length=12,
        unique=True,
        validators=[RegexValidator(PHONE_REGEX, "Телефон: код страны 375 и ещё 9 цифр.")],
        help_text="Только цифры, формат 375XXXXXXXXX.",
    )
    name = models.CharField("имя", max_length=150, blank=True, default="")

    class Meta:
        db_table = "clients"
        verbose_name = "клиент"
        verbose_name_plural = "клиенты"
        ordering = ["phone"]
        constraints = [
            models.CheckConstraint(
                condition=Q(phone__regex=PHONE_REGEX),
                name="clients_phone_format",
            ),
        ]

    def __str__(self) -> str:
        return self.name or self.phone
