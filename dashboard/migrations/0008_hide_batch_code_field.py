from django.db import migrations


def hide_batch_code(apps, schema_editor):
    FormFieldConfiguration = apps.get_model('dashboard', 'FormFieldConfiguration')
    FormFieldConfiguration.objects.filter(field_name='batch_code').update(
        is_active=False,
        visible=False,
        required=False,
    )


def show_batch_code(apps, schema_editor):
    FormFieldConfiguration = apps.get_model('dashboard', 'FormFieldConfiguration')
    FormFieldConfiguration.objects.filter(field_name='batch_code').update(
        is_active=True,
        visible=True,
        required=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('dashboard', '0007_reorder_education_details_fields'),
    ]

    operations = [
        migrations.RunPython(hide_batch_code, show_batch_code),
    ]
