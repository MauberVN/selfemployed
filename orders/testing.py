from django.db import connection

TRIGGERS = (
    ("orders", "orders_need_items"),
    ("order_items", "order_items_keep_one"),
    ("archived_orders", "archived_orders_need_items"),
    ("archived_order_items", "archived_order_items_keep_one"),
)


def allow_orders_without_services():
    """For tests of other rules, which use bare orders. The change is rolled back with the test."""
    with connection.cursor() as cursor:
        for table, trigger in TRIGGERS:
            cursor.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
