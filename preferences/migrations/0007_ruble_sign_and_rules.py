"""The sign of the Belarusian ruble is "Б"; the deletion rules are no longer offered in the
settings, so a saved rule returns to "ask" (it could not be changed any more)."""

from django.db import migrations, models


def forward(apps, schema_editor):
    Preferences = apps.get_model("preferences", "Preferences")
    Preferences.objects.filter(currency_symbol="Br").update(currency_symbol="Б")
    Preferences.objects.update(completed_order_rule="ask", canceled_order_rule="ask", client_rule="ask")


def backward(apps, schema_editor):
    apps.get_model("preferences", "Preferences").objects.filter(currency_symbol="Б").update(currency_symbol="Br")


class Migration(migrations.Migration):
    dependencies = [("preferences", "0006_preferences_theme")]

    operations = [
        migrations.AlterField(
            model_name="preferences",
            name="currency_symbol",
            field=models.CharField(blank=True, default="Б", max_length=6),
        ),
        migrations.RunPython(forward, backward),
    ]
