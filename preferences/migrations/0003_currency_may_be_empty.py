from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    """The currency sign may be empty: amounts are then shown without a sign."""

    dependencies = [("preferences", "0002_language")]

    operations = [
        migrations.AlterField(
            model_name="preferences",
            name="currency_symbol",
            field=models.CharField(blank=True, default="Br", max_length=6),
        ),
        migrations.RemoveConstraint(model_name="preferences", name="preferences_symbol_valid"),
        migrations.AddConstraint(
            model_name="preferences",
            constraint=models.CheckConstraint(
                condition=Q(currency_symbol__regex=r"^\S{0,6}$"), name="preferences_symbol_valid"
            ),
        ),
    ]
