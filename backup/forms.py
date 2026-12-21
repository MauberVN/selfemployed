from django import forms
from django.utils.translation import gettext_lazy as _

from .codec import MAX_ARCHIVE_BYTES, MODE_MERGE, MODE_REPLACE


class ImportForm(forms.Form):
    file = forms.FileField(
        label=_("Файл резервной копии"),
        error_messages={"required": _("Выберите файл резервной копии.")},
        widget=forms.ClearableFileInput(attrs={"accept": ".sebak"}),
    )
    mode = forms.ChoiceField(
        label=_("Что сделать с содержимым файла"),
        choices=[(MODE_MERGE, _("Добавить к текущим данным")), (MODE_REPLACE, _("Заменить текущие данные"))],
        initial=MODE_MERGE,
        required=False,
    )

    def clean_mode(self):
        return self.cleaned_data["mode"] or MODE_MERGE

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if upload.size > MAX_ARCHIVE_BYTES:
            raise forms.ValidationError(
                _("Файл слишком большой (не больше %(mb)d МБ)."),
                params={"mb": MAX_ARCHIVE_BYTES // (1024 * 1024)},
            )
        return upload
