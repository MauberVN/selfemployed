"""Statistics are built from the archive only (archived_orders and archived_order_items).

The views keep their names and columns, so the functions of migration 0001 need no change.
"""

import importlib

from django.db import migrations

_first = importlib.import_module("stats.migrations.0001_statistics_views")

FORWARD = """
CREATE OR REPLACE VIEW v_completed_orders AS
SELECT 'archive'::text AS source,
       a.id AS order_id,
       a.accepted_at,
       a.planned_at,
       a.completed_at,
       (SELECT COALESCE(SUM(ai.quantity * ai.unit_price), 0)
          FROM archived_order_items ai WHERE ai.archived_order_id = a.id) AS total_amount,
       CASE WHEN a.planned_at = a.accepted_at
            THEN (a.completed_at AT TIME ZONE 'Europe/Minsk')::date <= (a.planned_at AT TIME ZONE 'Europe/Minsk')::date
            ELSE a.completed_at <= a.planned_at
       END AS finished_in_time
  FROM archived_orders a
 WHERE a.completed_at IS NOT NULL;

CREATE OR REPLACE VIEW v_completed_items AS
SELECT 'archive'::text AS source,
       a.id AS order_id,
       ai.service_name,
       ai.quantity,
       ai.unit_price,
       a.completed_at
  FROM archived_orders a
  JOIN archived_order_items ai ON ai.archived_order_id = a.id
 WHERE a.completed_at IS NOT NULL;

CREATE OR REPLACE VIEW v_canceled_orders AS
SELECT 'archive'::text AS source, a.id AS order_id, a.accepted_at, a.canceled_at
  FROM archived_orders a
 WHERE a.canceled_at IS NOT NULL;

CREATE OR REPLACE VIEW v_order_intake AS
SELECT 'archive'::text AS source, a.id AS order_id, a.accepted_at
  FROM archived_orders a;
"""

BACKWARD = _first.CREATE_VIEWS.replace("CREATE VIEW", "CREATE OR REPLACE VIEW")


class Migration(migrations.Migration):
    dependencies = [("stats", "0001_statistics_views"), ("orders", "0007_order_needs_items")]

    operations = [migrations.RunSQL(FORWARD, reverse_sql=BACKWARD)]
