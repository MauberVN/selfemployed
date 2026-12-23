"""The options "4 hours", "8 hours" and "never" were removed: such settings become 2 hours.

Also the new names of the deletion rules.
"""

from django.db import migrations, models


def shorten(apps, schema_editor):
    Preferences = apps.get_model("preferences", "Preferences")
    Preferences.objects.filter(session_timeout_minutes__in=[0, 240, 480]).update(session_timeout_minutes=120)


RULES = [("ask", "Спрашивать"), ("archive", "Сохранять в архив"), ("discard", "Удалять навсегда")]


class Migration(migrations.Migration):
    dependencies = [("preferences", "0004_preferences_phone_code_and_more")]
    operations = [
        migrations.RunPython(shorten, migrations.RunPython.noop),
        *[
            migrations.AlterField(
                model_name="preferences",
                name=name,
                field=models.CharField(choices=RULES, default="ask", max_length=7),
            )
            for name in ("completed_order_rule", "canceled_order_rule", "client_rule")
        ],
    ]
