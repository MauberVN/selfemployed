"""A service must have a duration: estimated_duration > 0 (was >= 0, default 0).

Services that were saved without a duration get one hour, so that the new constraint can be
created on an existing database. Orders are not touched: their planned dates stay as they are.
"""

from datetime import timedelta

from django.db import migrations, models

FIX_EXISTING = "UPDATE services SET estimated_duration = interval '1 hour' WHERE estimated_duration <= interval '0'"


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(FIX_EXISTING, reverse_sql=migrations.RunSQL.noop),
        migrations.RemoveConstraint(model_name="service", name="services_duration_non_negative"),
        migrations.AlterField(
            model_name="service",
            name="estimated_duration",
            field=models.DurationField(
                help_text="Календарное время на одну штуку услуги.",
                verbose_name="оценочная длительность",
            ),
        ),
        migrations.AddConstraint(
            model_name="service",
            constraint=models.CheckConstraint(
                condition=models.Q(("estimated_duration__gt", timedelta(0))),
                name="services_duration_positive",
            ),
        ),
    ]
