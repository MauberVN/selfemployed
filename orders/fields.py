"""A model field stored in PostgreSQL as the ENUM type ``order_status``."""

from django.db import models

# The values of the database type, in the order of the workflow. The type itself is created by
# migration orders/0005_order_status_enum; the labels the person sees are in Order.Status.
ORDER_STATUS_TYPE = "order_status"


class OrderStatusField(models.CharField):
    """A CharField whose column has the PostgreSQL type ``order_status`` (ENUM).

    The values are still plain strings in Python ("accepted", "completed", "canceled"), so forms,
    choices and queries work as for any CharField. The database itself now refuses every other
    value, which replaces the old CHECK constraint ``orders_status_valid``.
    """

    def db_type(self, connection):
        return ORDER_STATUS_TYPE

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        return name, path, args, kwargs
