from django.db import migrations, models
from django.db.models import Q


def create_row(apps, schema_editor):
    """The single settings row (every column has its default)."""
    apps.get_model("preferences", "Preferences").objects.get_or_create(pk=1)


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Preferences",
            fields=[
                ("id", models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
                ("completed_order_rule", models.CharField(choices=[("ask", "Спрашивать"), ("archive", "Сохранять в статистике"), ("discard", "Удалять без сохранения")], default="ask", max_length=7)),
                ("canceled_order_rule", models.CharField(choices=[("ask", "Спрашивать"), ("archive", "Сохранять в статистике"), ("discard", "Удалять без сохранения")], default="ask", max_length=7)),
                ("client_rule", models.CharField(choices=[("ask", "Спрашивать"), ("archive", "Сохранять в статистике"), ("discard", "Удалять без сохранения")], default="ask", max_length=7)),
                ("currency_symbol", models.CharField(default="Br", max_length=6)),
                ("currency_position", models.CharField(choices=[("after", "После суммы"), ("before", "Перед суммой")], default="after", max_length=6)),
                ("decimal_separator", models.CharField(choices=[("comma", "Запятая"), ("point", "Точка")], default="comma", max_length=5)),
                ("session_timeout_minutes", models.PositiveSmallIntegerField(default=30)),
            ],
            options={"db_table": "preferences"},
        ),
        migrations.AddConstraint(
            model_name="preferences",
            constraint=models.CheckConstraint(condition=Q(id=1), name="preferences_single_row"),
        ),
        migrations.AddConstraint(
            model_name="preferences",
            constraint=models.CheckConstraint(
                condition=Q(completed_order_rule__in=["ask", "archive", "discard"])
                & Q(canceled_order_rule__in=["ask", "archive", "discard"])
                & Q(client_rule__in=["ask", "archive", "discard"]),
                name="preferences_rules_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="preferences",
            constraint=models.CheckConstraint(
                condition=Q(currency_position__in=["after", "before"]) & Q(decimal_separator__in=["comma", "point"]),
                name="preferences_format_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="preferences",
            constraint=models.CheckConstraint(condition=Q(currency_symbol__regex=r"^\S{1,6}$"), name="preferences_symbol_valid"),
        ),
        migrations.AddConstraint(
            model_name="preferences",
            constraint=models.CheckConstraint(condition=Q(session_timeout_minutes__lte=1440), name="preferences_timeout_valid"),
        ),
        migrations.RunPython(create_row, migrations.RunPython.noop),
    ]
