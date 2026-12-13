# Changes the stored phone format from 375XXXXXXXXX to +375XXXXXXXXX (E.164), keeping existing data.

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('clients', '0001_initial'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='client',
            name='clients_phone_format',
        ),
        migrations.AlterField(
            model_name='client',
            name='phone',
            field=models.CharField(help_text='Формат +375XXXXXXXXX.', max_length=13, unique=True, validators=[django.core.validators.RegexValidator('^\\+375[0-9]{9}$', 'Телефон: «+375» и ещё 9 цифр.')], verbose_name='телефон'),
        ),
        # Phones stored by step 1 look like 375XXXXXXXXX: add the "+" (and remove it on rollback).
        migrations.RunSQL(
            sql=r"UPDATE clients SET phone = '+' || phone WHERE phone ~ '^375[0-9]{9}$'",
            reverse_sql=r"UPDATE clients SET phone = substr(phone, 2) WHERE phone ~ '^\+375[0-9]{9}$'",
        ),
        migrations.AddConstraint(
            model_name='client',
            constraint=models.CheckConstraint(condition=models.Q(('phone__regex', '^\\+375[0-9]{9}$')), name='clients_phone_format'),
        ),
    ]
