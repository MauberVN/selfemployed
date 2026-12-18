from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.service_list, name="list"),
    path("new/", views.service_create, name="create"),
    path("price-list.pdf", views.service_price_list, name="price_list"),
    path("<int:pk>/edit/", views.service_edit, name="edit"),
    path("<int:pk>/toggle/", views.service_toggle_active, name="toggle"),
    path("<int:pk>/delete/", views.service_delete, name="delete"),
]
