from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from . import codec
from .forms import ExportForm, ImportForm


def _render_page(request, export_form=None, import_form=None, status=200):
    return render(
        request,
        "backup/index.html",
        {
            "export_form": export_form or ExportForm(prefix="export"),
            "import_form": import_form or ImportForm(prefix="import"),
            "counts": codec.current_counts(),
        },
        status=status,
    )


@require_GET
def index(request):
    return _render_page(request)


@require_POST
def export_backup(request):
    """Download a backup. POST, so that the password never appears in a URL or in the history."""
    form = ExportForm(request.POST, prefix="export")
    if not form.is_valid():
        return _render_page(request, export_form=form, status=400)
    content = codec.build_backup(form.cleaned_data["password"])
    stamp = timezone.localtime().strftime("%Y-%m-%d-%H%M")
    response = HttpResponse(content, content_type="application/zip")
    response["Content-Disposition"] = content_disposition_header(
        as_attachment=True, filename=f"selfemployed-backup-{stamp}.zip"
    )
    return response


@require_POST
def import_backup(request):
    form = ImportForm(request.POST, request.FILES, prefix="import")
    if form.is_valid():
        try:
            counts = codec.restore_backup(
                form.cleaned_data["file"].read(), form.cleaned_data["password"]
            )
        except codec.BackupPasswordError as exc:
            form.add_error("password", str(exc))
        except codec.BackupError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(
                request,
                _(
                    "Данные заменены. Клиентов: %(clients)d, услуг: %(services)d, заказов: %(orders)d, "
                    "архивных заказов: %(archived)d."
                )
                % {
                    "clients": counts["clients"],
                    "services": counts["services"],
                    "orders": counts["orders"],
                    "archived": counts["archived_orders"],
                },
            )
            return redirect("backup:index")
    return _render_page(request, import_form=form, status=400)
