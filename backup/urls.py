from django.urls import path

from . import views

app_name = "backup"

urlpatterns = [
    path("", views.index, name="index"),
    path("export/", views.export_backup, name="export"),
    path("import/", views.import_backup, name="import"),
]
