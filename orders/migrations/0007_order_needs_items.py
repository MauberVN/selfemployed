"""An order (also an archived one) cannot be saved without a service.

The check is a deferred constraint trigger: it runs at the end of the transaction, so an order
and its lines can still be written one after the other, and a whole order can be deleted.
"""

from django.db import migrations

FORWARD_SQL = r"""
DO $$
DECLARE
    bad text;
BEGIN
    SELECT string_agg(label, ', ') INTO bad FROM (
        SELECT 'order ' || o.id AS label FROM orders o
         WHERE NOT EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id)
        UNION ALL
        SELECT 'archived order ' || a.id FROM archived_orders a
         WHERE NOT EXISTS (SELECT 1 FROM archived_order_items i WHERE i.archived_order_id = a.id)
    ) AS empty_orders;
    IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'There are orders without services: %. Delete them or add services, then migrate again.', bad;
    END IF;
END $$;

-- TG_ARGV: orders table, items table, column of the item that names its order
CREATE FUNCTION require_order_items() RETURNS trigger AS $$
DECLARE
    v_id bigint;
    v_found boolean;
BEGIN
    IF TG_TABLE_NAME = TG_ARGV[0] THEN
        v_id := NEW.id;
    ELSE
        v_id := (to_jsonb(OLD) ->> TG_ARGV[2])::bigint;
    END IF;
    -- the lock makes two transactions that remove the last two lines take turns
    EXECUTE format('SELECT true FROM %I WHERE id = $1 FOR UPDATE', TG_ARGV[0]) INTO v_found USING v_id;
    IF v_found IS NULL THEN
        RETURN NULL;  -- the order itself has been deleted
    END IF;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I WHERE %I = $1)', TG_ARGV[1], TG_ARGV[2])
        INTO v_found USING v_id;
    IF NOT v_found THEN
        RAISE EXCEPTION 'order % in "%" has no services', v_id, TG_ARGV[0]
            USING ERRCODE = 'check_violation', CONSTRAINT = TG_NAME;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER orders_need_items
AFTER INSERT ON orders DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION require_order_items('orders', 'order_items', 'order_id');

CREATE CONSTRAINT TRIGGER order_items_keep_one
AFTER DELETE OR UPDATE OF order_id ON order_items DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION require_order_items('orders', 'order_items', 'order_id');

CREATE CONSTRAINT TRIGGER archived_orders_need_items
AFTER INSERT ON archived_orders DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION require_order_items('archived_orders', 'archived_order_items', 'archived_order_id');

CREATE CONSTRAINT TRIGGER archived_order_items_keep_one
AFTER DELETE OR UPDATE OF archived_order_id ON archived_order_items DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION require_order_items('archived_orders', 'archived_order_items', 'archived_order_id');
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS orders_need_items ON orders;
DROP TRIGGER IF EXISTS order_items_keep_one ON order_items;
DROP TRIGGER IF EXISTS archived_orders_need_items ON archived_orders;
DROP TRIGGER IF EXISTS archived_order_items_keep_one ON archived_order_items;
DROP FUNCTION IF EXISTS require_order_items();
"""


class Migration(migrations.Migration):
    dependencies = [("orders", "0006_delete_client_keeps_closed")]

    operations = [migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL)]
