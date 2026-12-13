"""Stored procedures that delete (and optionally archive) orders and clients.

sp_delete_order(order, archive)  - deletes an order; with archive = true it first copies the
                                   order to the archive tables (statistics only, no personal data).
sp_delete_client(client, archive_orders) - deletes a client together with all their orders, using
                                   sp_delete_order for every order.

The procedures run inside the caller's transaction: if anything fails, everything is rolled back.
Custom SQLSTATE codes are used for business errors:
    SE001 - the order / client does not exist
    SE002 - archiving is not allowed (an order in the status "accepted" cannot be archived)
"""

from django.db import migrations

FORWARD_SQL = r"""
CREATE PROCEDURE sp_delete_order(
    IN  p_order_id    bigint,
    IN  p_archive     boolean,
    OUT o_archived_id bigint
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_order orders%ROWTYPE;
BEGIN
    o_archived_id := NULL;

    -- lock the order so that nobody changes it while it is being archived
    SELECT * INTO v_order FROM orders WHERE id = p_order_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Заказ № % не найден.', p_order_id USING ERRCODE = 'SE001';
    END IF;

    IF p_archive THEN
        IF v_order.status = 'accepted' THEN
            RAISE EXCEPTION
                'Заказ в статусе «Принят» нельзя сохранить в статистике: сначала завершите или отмените его.'
                USING ERRCODE = 'SE002';
        END IF;

        INSERT INTO archived_orders (accepted_at, planned_at, completed_at, canceled_at)
        VALUES (v_order.accepted_at, v_order.planned_at, v_order.completed_at, v_order.canceled_at)
        RETURNING id INTO o_archived_id;

        -- the service name is copied: the service itself may be deleted later
        INSERT INTO archived_order_items (archived_order_id, service_name, quantity, unit_price)
        SELECT o_archived_id, s.name, oi.quantity, oi.unit_price
        FROM order_items oi
        JOIN services s ON s.id = oi.service_id
        WHERE oi.order_id = p_order_id;
    END IF;

    DELETE FROM order_items WHERE order_id = p_order_id;
    DELETE FROM orders WHERE id = p_order_id;
END;
$$;

CREATE PROCEDURE sp_delete_client(
    IN  p_client_id       bigint,
    IN  p_archive_orders  boolean,
    OUT o_archived        integer,
    OUT o_deleted         integer
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_order_id    bigint;
    v_archived_id bigint;
    v_open        integer;
BEGIN
    o_archived := 0;
    o_deleted  := 0;

    PERFORM 1 FROM clients WHERE id = p_client_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Клиент № % не найден.', p_client_id USING ERRCODE = 'SE001';
    END IF;

    IF p_archive_orders THEN
        SELECT count(*) INTO v_open
        FROM orders WHERE client_id = p_client_id AND status = 'accepted';
        IF v_open > 0 THEN
            RAISE EXCEPTION
                'У клиента есть незавершённые заказы (%): завершите или отмените их либо удалите без сохранения в статистике.',
                v_open
                USING ERRCODE = 'SE002';
        END IF;
    END IF;

    FOR v_order_id IN SELECT id FROM orders WHERE client_id = p_client_id ORDER BY id LOOP
        CALL sp_delete_order(v_order_id, p_archive_orders, v_archived_id);
        IF v_archived_id IS NOT NULL THEN
            o_archived := o_archived + 1;
        ELSE
            o_deleted := o_deleted + 1;
        END IF;
    END LOOP;

    DELETE FROM clients WHERE id = p_client_id;
END;
$$;
"""

REVERSE_SQL = r"""
DROP PROCEDURE IF EXISTS sp_delete_client(bigint, boolean);
DROP PROCEDURE IF EXISTS sp_delete_order(bigint, boolean);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0003_order_triggers"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
