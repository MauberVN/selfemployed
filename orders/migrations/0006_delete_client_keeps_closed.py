"""sp_delete_client(client, archive_orders=true) no longer refuses a client with accepted orders:
the completed and canceled ones go to the archive, the accepted ones are deleted."""

from django.db import migrations

FORWARD_SQL = r"""
CREATE OR REPLACE PROCEDURE sp_delete_client(
    IN  p_client_id       bigint,
    IN  p_archive_orders  boolean,
    OUT o_archived        integer,
    OUT o_deleted         integer
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_order_id    bigint;
    v_status      order_status;
    v_archived_id bigint;
BEGIN
    o_archived := 0;
    o_deleted  := 0;

    PERFORM 1 FROM clients WHERE id = p_client_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Клиент № % не найден.', p_client_id USING ERRCODE = 'SE001';
    END IF;

    FOR v_order_id, v_status IN SELECT id, status FROM orders WHERE client_id = p_client_id ORDER BY id LOOP
        -- an accepted order has nothing to keep in the statistics: it is only deleted
        CALL sp_delete_order(v_order_id, p_archive_orders AND v_status <> 'accepted', v_archived_id);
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
CREATE OR REPLACE PROCEDURE sp_delete_client(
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


class Migration(migrations.Migration):
    dependencies = [("orders", "0005_order_status_enum")]

    operations = [migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL)]
