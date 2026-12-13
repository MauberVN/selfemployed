from django.contrib import admin

from .models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 1


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "client", "status", "accepted_at", "planned_at", "completed_at", "canceled_at")
    list_filter = ("status",)
    inlines = [OrderItemInline]


class ArchivedOrderItemInline(admin.TabularInline):
    model = ArchivedOrderItem
    extra = 0


@admin.register(ArchivedOrder)
class ArchivedOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "status", "accepted_at", "planned_at", "completed_at", "canceled_at")
    readonly_fields = ("status",)
    inlines = [ArchivedOrderItemInline]
