"""Database functions and triggers that keep order dates consistent.

* orders_before_write   - fills / clears completed_at and canceled_at according to the status
                          and sets or recalculates planned_at (see the rules in the comments).
* order_items_after_write - recalculates planned_at of an order when its items change.

clock_timestamp() is used (not now()): now() is the START of the transaction, so inside a long
transaction it could be earlier than an "accepted_at" created later in the same transaction and
the CHECK constraints would reject the row.
"""

from django.db import migrations

FORWARD_SQL = r"""
-- Total estimated duration of an order: sum of (service duration x quantity) over its items.
CREATE FUNCTION order_planned_duration(p_order_id bigint) RETURNS interval AS $$
    SELECT COALESCE(SUM(s.estimated_duration * oi.quantity), interval '0')
    FROM order_items oi
    JOIN services s ON s.id = oi.service_id
    WHERE oi.order_id = p_order_id;
$$ LANGUAGE sql STABLE;

-- BEFORE INSERT OR UPDATE ON orders
CREATE FUNCTION orders_before_write() RETURNS trigger AS $$
BEGIN
    -- A stale ORM object may send NULL: keep the stored planned date.
    IF TG_OP = 'UPDATE' AND NEW.planned_at IS NULL THEN
        NEW.planned_at := OLD.planned_at;
    END IF;

    -- 1. Closing dates follow the status. A date typed by hand is kept.
    IF NEW.status = 'completed' THEN
        IF TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM 'completed' THEN
            NEW.completed_at := COALESCE(NEW.completed_at, clock_timestamp());
        END IF;
        NEW.canceled_at := NULL;
    ELSIF NEW.status = 'canceled' THEN
        IF TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM 'canceled' THEN
            NEW.canceled_at := COALESCE(NEW.canceled_at, clock_timestamp());
        END IF;
        NEW.completed_at := NULL;
    ELSE
        NEW.completed_at := NULL;
        NEW.canceled_at  := NULL;
    END IF;

    -- 2. Planned date.
    IF TG_OP = 'INSERT' THEN
        -- the items do not exist yet: the planned date equals the accepted date for now
        NEW.planned_at := COALESCE(NEW.planned_at, NEW.accepted_at);
    ELSIF NEW.accepted_at IS DISTINCT FROM OLD.accepted_at
          AND NEW.planned_at IS NOT DISTINCT FROM OLD.planned_at THEN
        -- the accepted date was changed (and the planned date was not): recalculate
        NEW.planned_at := NEW.accepted_at + order_planned_duration(NEW.id);
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_orders_before_write
BEFORE INSERT OR UPDATE ON orders
FOR EACH ROW EXECUTE FUNCTION orders_before_write();

-- AFTER INSERT OR UPDATE OR DELETE ON order_items
CREATE FUNCTION order_items_after_write() RETURNS trigger AS $$
DECLARE
    v_order_id bigint;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_order_id := OLD.order_id;
    ELSE
        v_order_id := NEW.order_id;
    END IF;

    UPDATE orders
    SET planned_at = accepted_at + order_planned_duration(id)
    WHERE id = v_order_id;

    -- an item moved from one order to another: recalculate the old order too
    IF TG_OP = 'UPDATE' AND OLD.order_id IS DISTINCT FROM NEW.order_id THEN
        UPDATE orders
        SET planned_at = accepted_at + order_planned_duration(id)
        WHERE id = OLD.order_id;
    END IF;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_order_items_after_write
AFTER INSERT OR UPDATE OR DELETE ON order_items
FOR EACH ROW EXECUTE FUNCTION order_items_after_write();
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS trg_order_items_after_write ON order_items;
DROP TRIGGER IF EXISTS trg_orders_before_write ON orders;
DROP FUNCTION IF EXISTS order_items_after_write();
DROP FUNCTION IF EXISTS orders_before_write();
DROP FUNCTION IF EXISTS order_planned_duration(bigint);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0002_partial_indexes"),
        ("catalog", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
