from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from catalog.models import Service
from clients.models import Client

from .models import ArchivedOrder, Order
from .services import (
    DuplicateServiceError,
    EmptyOrderError,
    InactiveServiceError,
    InvalidDatesError,
    InvalidQuantityError,
    ItemChange,
    ItemError,
    NotFoundError,
    OrderItemData,
    OrderServiceError,
    change_status,
    create_order,
    delete_archived_order,
    delete_order,
    update_order,
)


class EditTestCase(TestCase):
    def setUp(self):
        self.client_obj = Client.objects.create(phone="+375291234567", name="Иван")
        self.hour = Service.objects.create(name="Час", price=Decimal("100"), estimated_duration=timedelta(hours=1))
        self.day = Service.objects.create(name="День", price=Decimal("500"), estimated_duration=timedelta(days=1))
        self.accepted = timezone.now() - timedelta(days=3)
        self.order = create_order(self.client_obj, [OrderItemData(self.hour, 2)], accepted_at=self.accepted)
        self.item = self.order.items.get()

    def keep(self, quantity=2, price=None):
        return ItemChange(self.hour, quantity, price, item_id=self.item.pk)

    def edit(self, items, **kwargs):
        defaults = dict(client=self.client_obj, description="")
        defaults.update(kwargs)
        return update_order(self.order.pk, items=items, **defaults)


class UpdateOrderTests(EditTestCase):
    def test_changing_quantity_recalculates_the_planned_date(self):
        order = self.edit([self.keep(quantity=5)])
        self.assertEqual(order.planned_at - order.accepted_at, timedelta(hours=5))

    def test_adding_and_removing_lines(self):
        order = self.edit([self.keep(), ItemChange(self.day, 1)])
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.planned_at - order.accepted_at, timedelta(days=1, hours=2))
        day_item = order.items.get(service=self.day)
        order = self.edit(
            [
                ItemChange(self.hour, 2, item_id=self.item.pk, delete=True),
                ItemChange(self.day, 1, item_id=day_item.pk),
            ]
        )
        self.assertEqual(list(order.items.values_list("service__name", flat=True)), ["День"])

    def test_the_price_of_a_line_can_be_edited_and_is_kept_otherwise(self):
        self.edit([self.keep(price=Decimal("80"))])
        self.item.refresh_from_db()
        self.assertEqual(self.item.unit_price, Decimal("80.00"))
        self.edit([self.keep()])
        self.item.refresh_from_db()
        self.assertEqual(self.item.unit_price, Decimal("80.00"))

    def test_an_order_cannot_become_empty(self):
        with self.assertRaises(EmptyOrderError):
            self.edit([ItemChange(self.hour, 2, item_id=self.item.pk, delete=True)])

    def test_validation_errors(self):
        with self.assertRaises(DuplicateServiceError):
            self.edit([self.keep(), ItemChange(self.hour, 1)])
        with self.assertRaises(InvalidQuantityError):
            self.edit([self.keep(quantity=0)])
        self.day.is_active = False
        self.day.save()
        with self.assertRaises(InactiveServiceError):
            self.edit([self.keep(), ItemChange(self.day, 1)])

    def test_an_inactive_service_may_stay_in_an_existing_line(self):
        self.hour.is_active = False
        self.hour.save()
        order = self.edit([self.keep(quantity=3)])
        self.assertEqual(order.items.get().quantity, 3)

    def test_the_service_of_a_line_can_be_changed(self):
        order = self.edit([ItemChange(self.day, 2, item_id=self.item.pk)])
        line = order.items.get()
        self.assertEqual((line.service, line.quantity, line.unit_price), (self.day, 2, self.day.price))
        # the planned date follows the new service
        self.assertEqual(order.planned_at - order.accepted_at, self.day.estimated_duration * 2)

    def test_two_lines_can_swap_their_services(self):
        self.edit([self.keep(), ItemChange(self.day, 1)])
        first, second = self.order.items.order_by("pk")
        order = self.edit(
            [ItemChange(self.day, 1, item_id=first.pk), ItemChange(self.hour, 1, item_id=second.pk)]
        )
        self.assertEqual({i.service for i in order.items.all()}, {self.hour, self.day})

    def test_a_line_cannot_get_an_inactive_service(self):
        self.day.is_active = False
        self.day.save()
        with self.assertRaises(InactiveServiceError):
            self.edit([ItemChange(self.day, 2, item_id=self.item.pk)])

    def test_a_line_of_another_order_is_refused(self):
        with self.assertRaises(ItemError):
            self.edit([ItemChange(self.hour, 2, item_id=999999)])

    def test_changing_the_accepted_date_moves_the_planned_date(self):
        new_accepted = self.accepted - timedelta(days=1)
        order = self.edit([self.keep()], accepted_at=new_accepted)
        self.assertEqual(order.planned_at - order.accepted_at, timedelta(hours=2))

    def test_a_manual_planned_date_survives_until_the_lines_change(self):
        planned = self.accepted + timedelta(days=7)
        order = self.edit([self.keep()], planned_at=planned)
        self.assertEqual(order.planned_at.replace(second=0, microsecond=0), planned.replace(second=0, microsecond=0))
        order = self.edit([self.keep(quantity=1)])
        self.assertEqual(order.planned_at - order.accepted_at, timedelta(hours=1))

    def test_a_date_typed_back_unchanged_is_not_an_edit(self):
        planned_to_the_minute = self.order.planned_at.replace(second=0, microsecond=0)
        order = self.edit([self.keep()], accepted_at=self.order.accepted_at.replace(second=0, microsecond=0), planned_at=planned_to_the_minute)
        self.assertEqual(order.planned_at, self.order.planned_at)

    def test_contradicting_dates_are_reported(self):
        with self.assertRaises(InvalidDatesError):
            self.edit([self.keep()], planned_at=self.accepted - timedelta(hours=1))
        self.order.refresh_from_db()
        self.assertEqual(self.order.items.count(), 1)  # nothing was changed

    def test_closing_dates_are_edited_only_in_their_status(self):
        change_status(self.order.pk, "completed")
        completed = timezone.now() - timedelta(days=1)
        order = self.edit([self.keep()], completed_at=completed, canceled_at=timezone.now())
        self.assertEqual(order.completed_at.replace(second=0, microsecond=0), completed.replace(second=0, microsecond=0))
        self.assertIsNone(order.canceled_at)

    def test_client_and_description_are_updated(self):
        other = Client.objects.create(phone="+375447654321")
        order = self.edit([self.keep()], client=other, description="Новое")
        self.assertEqual((order.client_id, order.description), (other.pk, "Новое"))

    def test_missing_order(self):
        with self.assertRaises(NotFoundError):
            update_order(999999, client=self.client_obj, description="", items=[ItemChange(self.hour, 1)])


class ChangeStatusTests(EditTestCase):
    def test_any_transition_sets_and_clears_the_dates(self):
        order = change_status(self.order.pk, "completed")
        self.assertIsNotNone(order.completed_at)
        order = change_status(self.order.pk, "canceled")
        self.assertIsNone(order.completed_at)
        self.assertIsNotNone(order.canceled_at)
        order = change_status(self.order.pk, "accepted")
        self.assertEqual((order.completed_at, order.canceled_at), (None, None))

    def test_same_status_changes_nothing(self):
        before = Order.objects.get(pk=self.order.pk)
        after = change_status(self.order.pk, "accepted")
        self.assertEqual(before.planned_at, after.planned_at)

    def test_errors(self):
        with self.assertRaises(OrderServiceError):
            change_status(self.order.pk, "unknown")
        with self.assertRaises(NotFoundError):
            change_status(999999, "completed")


class ArchiveDeletionTests(EditTestCase):
    def test_delete_archived_order(self):
        change_status(self.order.pk, "completed")
        archived = delete_order(Order.objects.get(pk=self.order.pk), archive=True)
        delete_archived_order(archived.pk)
        self.assertFalse(ArchivedOrder.objects.exists())
        with self.assertRaises(NotFoundError):
            delete_archived_order(archived.pk)
