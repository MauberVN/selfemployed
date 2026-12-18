from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("", views.order_list, name="index"),
    path("new/", views.order_create, name="create"),
    path("calendar/", views.order_calendar, name="calendar"),
    path("calendar/events/", views.calendar_events, name="calendar_events"),
    path("archive/", views.archive_list, name="archive"),
    path("archive/<int:pk>/delete/", views.archive_delete, name="archive_delete"),
    path("<int:pk>/", views.order_detail, name="detail"),
    path("<int:pk>/edit/", views.order_edit, name="edit"),
    path("<int:pk>/status/", views.order_status, name="status"),
    path("<int:pk>/delete/", views.order_delete, name="delete"),
]
