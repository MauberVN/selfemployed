"""Views and SQL functions for the statistics page (step 5).

The data of statistics lives in two places: working tables (orders, order_items) and the archive
(archived_orders, archived_order_items: closed orders without personal data). The views glue them
together with UNION ALL, so every query below reads "live + archive" as one set:

    v_completed_orders  - completed orders: dates, total amount, "finished in time" flag
    v_completed_items   - lines of completed orders (service name, quantity, unit price)
    v_canceled_orders   - canceled orders
    v_order_intake      - every order with its accepted date (working + archive, any status)

The functions are LANGUAGE sql (there is no procedural logic to write) and are STABLE. Their bodies
use $1, $2 ... on purpose: the `explain_stats` command reads a body from pg_proc and runs
EXPLAIN ANALYZE on exactly the same text.

Periods are half-open: [from, to). Months are cut in the time zone passed to stats_monthly
(settings.TIME_ZONE). "Finished in time" repeats the rule of orders/rules.py: with no real
deadline (planned = accepted) calendar days in Europe/Minsk are compared, otherwise moments.
"""

from django.db import migrations

CREATE_VIEWS = """
-- Completed orders: working tables + archive.
-- The archive branch filters on completed_at (not on the generated status column) so that the
-- partial index archived_completed_at_idx can be used.
CREATE VIEW v_completed_orders AS
SELECT 'live'::text AS source,
       o.id AS order_id,
       o.accepted_at,
       o.planned_at,
       o.completed_at,
       (SELECT COALESCE(SUM(oi.quantity * oi.unit_price), 0)
          FROM order_items oi WHERE oi.order_id = o.id) AS total_amount,
       CASE WHEN o.planned_at = o.accepted_at
            THEN (o.completed_at AT TIME ZONE 'Europe/Minsk')::date <= (o.planned_at AT TIME ZONE 'Europe/Minsk')::date
            ELSE o.completed_at <= o.planned_at
       END AS finished_in_time
  FROM orders o
 WHERE o.status = 'completed'
UNION ALL
SELECT 'archive'::text,
       a.id,
       a.accepted_at,
       a.planned_at,
       a.completed_at,
       (SELECT COALESCE(SUM(ai.quantity * ai.unit_price), 0)
          FROM archived_order_items ai WHERE ai.archived_order_id = a.id),
       CASE WHEN a.planned_at = a.accepted_at
            THEN (a.completed_at AT TIME ZONE 'Europe/Minsk')::date <= (a.planned_at AT TIME ZONE 'Europe/Minsk')::date
            ELSE a.completed_at <= a.planned_at
       END
  FROM archived_orders a
 WHERE a.completed_at IS NOT NULL;

-- Lines of completed orders (for the top of services).
CREATE VIEW v_completed_items AS
SELECT 'live'::text AS source,
       o.id AS order_id,
       s.name AS service_name,
       oi.quantity,
       oi.unit_price,
       o.completed_at
  FROM orders o
  JOIN order_items oi ON oi.order_id = o.id
  JOIN services s ON s.id = oi.service_id
 WHERE o.status = 'completed'
UNION ALL
SELECT 'archive'::text,
       a.id,
       ai.service_name,
       ai.quantity,
       ai.unit_price,
       a.completed_at
  FROM archived_orders a
  JOIN archived_order_items ai ON ai.archived_order_id = a.id
 WHERE a.completed_at IS NOT NULL;

-- Canceled orders.
CREATE VIEW v_canceled_orders AS
SELECT 'live'::text AS source, o.id AS order_id, o.accepted_at, o.canceled_at
  FROM orders o
 WHERE o.status = 'canceled'
UNION ALL
SELECT 'archive'::text, a.id, a.accepted_at, a.canceled_at
  FROM archived_orders a
 WHERE a.canceled_at IS NOT NULL;

-- Every order by its accepted date (how many orders were taken in a period).
CREATE VIEW v_order_intake AS
SELECT 'live'::text AS source, o.id AS order_id, o.accepted_at
  FROM orders o
UNION ALL
SELECT 'archive'::text, a.id, a.accepted_at
  FROM archived_orders a;
"""

DROP_VIEWS = """
DROP VIEW IF EXISTS v_order_intake;
DROP VIEW IF EXISTS v_canceled_orders;
DROP VIEW IF EXISTS v_completed_items;
DROP VIEW IF EXISTS v_completed_orders;
"""

CREATE_FUNCTIONS = """
-- Totals of a period: $1 = start (inclusive), $2 = end (exclusive).
-- Income, count and average check, average time to complete, how many were in time (by
-- completed_at); how many orders were accepted (by accepted_at) and canceled (by canceled_at).
CREATE FUNCTION stats_summary(timestamptz, timestamptz)
RETURNS TABLE (
    income          numeric,
    completed_count bigint,
    avg_check       numeric,
    avg_duration    interval,
    in_time_count   bigint,
    accepted_count  bigint,
    canceled_count  bigint
)
LANGUAGE sql STABLE AS $body$
SELECT COALESCE(SUM(c.total_amount), 0),
       COUNT(*),
       AVG(c.total_amount),
       AVG(c.completed_at - c.accepted_at),
       COUNT(*) FILTER (WHERE c.finished_in_time),
       (SELECT COUNT(*) FROM v_order_intake i
         WHERE i.accepted_at >= $1 AND i.accepted_at < $2),
       (SELECT COUNT(*) FROM v_canceled_orders x
         WHERE x.canceled_at >= $1 AND x.canceled_at < $2)
  FROM v_completed_orders c
 WHERE c.completed_at >= $1 AND c.completed_at < $2
$body$;

-- Income by month: $1 = first month, $2 = last month (any day of them), $3 = time zone name.
-- Every month of the range is returned, also those without orders (income 0).
CREATE FUNCTION stats_monthly(date, date, text)
RETURNS TABLE (month date, income numeric, completed_count bigint)
LANGUAGE sql STABLE AS $body$
WITH bounds AS (
    SELECT date_trunc('month', $1::timestamp)::date AS first_month,
           date_trunc('month', $2::timestamp)::date AS last_month
), months AS (
    SELECT generate_series(first_month, last_month, interval '1 month')::date AS month
      FROM bounds
), sums AS (
    SELECT date_trunc('month', c.completed_at AT TIME ZONE $3)::date AS month,
           SUM(c.total_amount) AS income,
           COUNT(*)            AS completed_count
      FROM v_completed_orders c, bounds b
     WHERE c.completed_at >= (b.first_month::timestamp AT TIME ZONE $3)
       AND c.completed_at <  ((b.last_month + interval '1 month')::timestamp AT TIME ZONE $3)
     GROUP BY 1
)
SELECT m.month, COALESCE(s.income, 0), COALESCE(s.completed_count, 0)
  FROM months m
  LEFT JOIN sums s ON s.month = m.month
 ORDER BY m.month
$body$;

-- Services of completed orders of a period: revenue, number of orders, units.
-- $1 = start (inclusive), $2 = end (exclusive). Services are grouped by name (a renamed service
-- is counted separately: an accepted limitation, see 02_DATABASE_STRUCTURE.md).
CREATE FUNCTION stats_top_services(timestamptz, timestamptz)
RETURNS TABLE (service_name text, revenue numeric, orders_count bigint, units bigint)
LANGUAGE sql STABLE AS $body$
SELECT i.service_name::text,
       SUM(i.quantity * i.unit_price),
       COUNT(DISTINCT (i.source, i.order_id)),
       SUM(i.quantity)::bigint
  FROM v_completed_items i
 WHERE i.completed_at >= $1 AND i.completed_at < $2
 GROUP BY i.service_name
$body$;
"""

DROP_FUNCTIONS = """
DROP FUNCTION IF EXISTS stats_top_services(timestamptz, timestamptz);
DROP FUNCTION IF EXISTS stats_monthly(date, date, text);
DROP FUNCTION IF EXISTS stats_summary(timestamptz, timestamptz);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0004_delete_procedures"),
    ]

    operations = [
        migrations.RunSQL(CREATE_VIEWS, reverse_sql=DROP_VIEWS),
        migrations.RunSQL(CREATE_FUNCTIONS, reverse_sql=DROP_FUNCTIONS),
    ]
