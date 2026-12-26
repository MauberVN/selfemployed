"""A small, fully known data set for the statistics tests (dates in Europe/Minsk, UTC+3).

Period of reference: November 2026. Hand-calculated expectations are in test_queries.py.

  order  accepted        closed                    items                      note
  O1     10-28 10:00     completed 11-02 12:00     Диагностика x1, Консульт x2  late (planned 10-29 11:00), total 200
  O2     11-03 09:00     completed 11-04 18:00     Диагностика x2               in time, total 200
  O3     11-10 09:00     completed 11-10 18:00     Консультация x1              no deadline (planned = accepted by hand), same day: in time, total 50
  O4     11-12 09:00     completed 11-14 10:00     Консультация x1              no deadline (planned = accepted by hand), next day: late, total 50
  O5     11-20 09:00     canceled  11-21 09:00     Диагностика x1
  O6     11-25 09:00     (accepted)                Диагностика x1
  O8     11-30 08:00     completed 11-30 23:59     Диагностика x1               in time, last minute of November, total 100
  O9     11-28 09:00     completed 12-01 00:00     Диагностика x1               first moment of December (UTC says November!), total 100
  O10    10-31 12:00     completed 11-01 00:30     Диагностика x1               in time, November in Minsk, October in UTC, total 100
  AO1    11-05 09:00     completed 11-06 10:00     archive: Диагностика x1 (100), Старая услуга x1 (30), in time, total 130
  AO2    11-08 09:00     canceled  11-09 09:00     archive
"""

from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from catalog.models import Service
from clients.models import Client
from orders.models import ArchivedOrder, ArchivedOrderItem, Order
from orders.services import OrderItemData, create_order, delete_order


def at(month, day, hour=0, minute=0, year=2026):
    return timezone.make_aware(datetime(year, month, day, hour, minute))


def build_dataset():
    client = Client.objects.create(phone="+375291234567", name="Иван")
    audit = Service.objects.create(name="Диагностика", price=Decimal("100"), estimated_duration=timedelta(days=1))
    advice = Service.objects.create(name="Консультация", price=Decimal("50"), estimated_duration=timedelta(minutes=30))
    orders = {}

    def live(key, accepted, items, status="accepted", closed=None, no_deadline=False):
        # "no deadline": the planned date is set by hand to the accepted date
        order = create_order(
            client,
            [OrderItemData(s, q) for s, q in items],
            accepted_at=accepted,
            planned_at=accepted if no_deadline else None,
        )
        if status == "completed":
            Order.objects.filter(pk=order.pk).update(status="completed", completed_at=closed)
        elif status == "canceled":
            Order.objects.filter(pk=order.pk).update(status="canceled", canceled_at=closed)
        order.refresh_from_db()
        # statistics are built from the archive: a closed order is moved there
        orders[key] = delete_order(order, archive=True) if status != "accepted" else order

    live("O1", at(10, 28, 10), [(audit, 1), (advice, 2)], "completed", at(11, 2, 12))
    live("O2", at(11, 3, 9), [(audit, 2)], "completed", at(11, 4, 18))
    live("O3", at(11, 10, 9), [(advice, 1)], "completed", at(11, 10, 18), no_deadline=True)
    live("O4", at(11, 12, 9), [(advice, 1)], "completed", at(11, 14, 10), no_deadline=True)
    live("O5", at(11, 20, 9), [(audit, 1)], "canceled", at(11, 21, 9))
    live("O6", at(11, 25, 9), [(audit, 1)])
    live("O8", at(11, 30, 8), [(audit, 1)], "completed", at(11, 30, 23, 59))
    live("O9", at(11, 28, 9), [(audit, 1)], "completed", at(12, 1, 0, 0))
    live("O10", at(10, 31, 12), [(audit, 1)], "completed", at(11, 1, 0, 30))

    ao1 = ArchivedOrder.objects.create(accepted_at=at(11, 5, 9), planned_at=at(11, 7, 9), completed_at=at(11, 6, 10))
    ArchivedOrderItem.objects.create(archived_order=ao1, service_name="Диагностика", quantity=1, unit_price=Decimal("100"))
    ArchivedOrderItem.objects.create(archived_order=ao1, service_name="Старая услуга", quantity=1, unit_price=Decimal("30"))
    ao2 = ArchivedOrder.objects.create(accepted_at=at(11, 8, 9), planned_at=at(11, 9, 9), canceled_at=at(11, 9, 9))
    ArchivedOrderItem.objects.create(archived_order=ao2, service_name="Диагностика", quantity=1, unit_price=Decimal("100"))
    orders["AO1"], orders["AO2"] = ao1, ao2
    return orders
