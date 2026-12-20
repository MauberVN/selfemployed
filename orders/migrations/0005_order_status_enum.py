"""The status of an order becomes a PostgreSQL ENUM type (``order_status``).

Before: ``orders.status`` was varchar(9) guarded by the CHECK constraint ``orders_status_valid``
and ``archived_orders.status`` was a generated varchar. After: both columns have the type
``order_status`` ('accepted', 'completed', 'canceled'). The database itself now refuses every
other value, the values are stored in 4 bytes, and the type has one name in one place.

PostgreSQL cannot change the type of a column that views, indexes or constraints use, so the
migration drops those, changes the type and creates them again with the same definitions:

* the three statistics views (they read ``orders.status``; their text is taken from stats/0001),
* the two partial indexes of ``orders``,
* the two CHECK constraints that compare the status with the closing dates,
* the generated column ``archived_orders.status`` (a generated column cannot change its type, so
  it is dropped and added again; its values are always derived from the dates).

The triggers and the stored procedures compare the status with text literals ('completed', ...),
which PostgreSQL reads as values of the enum type: they need no change.
"""

import importlib

import django.db.models.functions.comparison
from django.db import migrations, models

import orders.fields

_stats = importlib.import_module("stats.migrations.0001_statistics_views")

# ---------------------------------------------------------------------------- forward

FORWARD_BEFORE = """
CREATE TYPE order_status AS ENUM ('accepted', 'completed', 'canceled');

ALTER TABLE orders DROP CONSTRAINT orders_status_valid;
ALTER TABLE orders DROP CONSTRAINT orders_completed_at_matches_status;
ALTER TABLE orders DROP CONSTRAINT orders_canceled_at_matches_status;
DROP INDEX orders_active_planned_idx;
DROP INDEX orders_completed_at_idx;
"""

FORWARD_AFTER = """
ALTER TABLE orders ALTER COLUMN status TYPE order_status USING status::order_status;

ALTER TABLE orders ADD CONSTRAINT orders_completed_at_matches_status CHECK (
    (status = 'completed' AND completed_at IS NOT NULL)
    OR (NOT (status = 'completed') AND completed_at IS NULL));
ALTER TABLE orders ADD CONSTRAINT orders_canceled_at_matches_status CHECK (
    (status = 'canceled' AND canceled_at IS NOT NULL)
    OR (NOT (status = 'canceled') AND canceled_at IS NULL));
CREATE INDEX orders_active_planned_idx ON orders (planned_at) WHERE status = 'accepted';
CREATE INDEX orders_completed_at_idx ON orders (completed_at) WHERE status = 'completed';

ALTER TABLE archived_orders DROP COLUMN status;
ALTER TABLE archived_orders ADD COLUMN status order_status GENERATED ALWAYS AS (
    CASE WHEN completed_at IS NOT NULL
         THEN ('completed')::order_status
         ELSE ('canceled')::order_status END) STORED;
"""

# ---------------------------------------------------------------------------- backward

BACKWARD_BEFORE = """
ALTER TABLE orders DROP CONSTRAINT orders_completed_at_matches_status;
ALTER TABLE orders DROP CONSTRAINT orders_canceled_at_matches_status;
DROP INDEX orders_active_planned_idx;
DROP INDEX orders_completed_at_idx;
"""

BACKWARD_AFTER = """
ALTER TABLE orders ALTER COLUMN status TYPE varchar(9) USING status::text;

ALTER TABLE orders ADD CONSTRAINT orders_status_valid
    CHECK (status IN ('accepted', 'completed', 'canceled'));
ALTER TABLE orders ADD CONSTRAINT orders_completed_at_matches_status CHECK (
    (status = 'completed' AND completed_at IS NOT NULL)
    OR (NOT (status = 'completed') AND completed_at IS NULL));
ALTER TABLE orders ADD CONSTRAINT orders_canceled_at_matches_status CHECK (
    (status = 'canceled' AND canceled_at IS NOT NULL)
    OR (NOT (status = 'canceled') AND canceled_at IS NULL));
CREATE INDEX orders_active_planned_idx ON orders (planned_at) WHERE status = 'accepted';
CREATE INDEX orders_completed_at_idx ON orders (completed_at) WHERE status = 'completed';

ALTER TABLE archived_orders DROP COLUMN status;
ALTER TABLE archived_orders ADD COLUMN status varchar(9) GENERATED ALWAYS AS (
    CASE WHEN completed_at IS NOT NULL THEN 'completed' ELSE 'canceled' END) STORED;

DROP TYPE order_status;
"""



class Migration(migrations.Migration):
    # the statistics views must exist before they are dropped and created again
    dependencies = [
        ("orders", "0004_delete_procedures"),
        ("stats", "0001_statistics_views"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(_stats.DROP_VIEWS, reverse_sql=_stats.CREATE_VIEWS),
                migrations.RunSQL(FORWARD_BEFORE, reverse_sql=BACKWARD_AFTER),
                migrations.RunSQL(FORWARD_AFTER, reverse_sql=BACKWARD_BEFORE),
                migrations.RunSQL(_stats.CREATE_VIEWS, reverse_sql=_stats.DROP_VIEWS),
            ],
            state_operations=[
                migrations.RemoveConstraint(model_name="order", name="orders_status_valid"),
                migrations.AlterField(
                    model_name="archivedorder",
                    name="status",
                    field=models.GeneratedField(
                        db_persist=True,
                        expression=models.Case(
                            models.When(
                                completed_at__isnull=False,
                                then=django.db.models.functions.comparison.Cast(
                                    models.Value("completed"),
                                    output_field=orders.fields.OrderStatusField(max_length=9),
                                ),
                            ),
                            default=django.db.models.functions.comparison.Cast(
                                models.Value("canceled"),
                                output_field=orders.fields.OrderStatusField(max_length=9),
                            ),
                        ),
                        output_field=orders.fields.OrderStatusField(max_length=9),
                        verbose_name="статус",
                    ),
                ),
                migrations.AlterField(
                    model_name="order",
                    name="status",
                    field=orders.fields.OrderStatusField(
                        choices=[
                            ("accepted", "Принят"),
                            ("completed", "Завершён"),
                            ("canceled", "Отменён"),
                        ],
                        default="accepted",
                        max_length=9,
                        verbose_name="статус",
                    ),
                ),
            ],
        ),
    ]
