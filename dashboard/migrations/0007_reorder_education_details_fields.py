from django.db import migrations


NEW_EDUCATION_FIELD_ORDER = [
    ('program_opting', 1),
    ('applying_qualification', 2),
    ('mode_of_qualification', 3),
    ('completion_status', 4),
    ('qualification', 5),
    ('custom_stream', 6),
    ('percentage', 7),
    ('year_of_passing', 8),
    ('training_partner', 9),
    ('batch_code', 10),
    ('institution', 11),
    ('hall_ticket_number', 12),
    ('registration_number', 13),
    ('abc_id', 14),
    ('nielit_registration_number', 15),
]

OLD_EDUCATION_FIELD_ORDER = [
    ('applying_qualification', 1),
    ('mode_of_qualification', 2),
    ('completion_status', 3),
    ('qualification', 4),
    ('custom_stream', 5),
    ('percentage', 6),
    ('year_of_passing', 7),
    ('training_partner', 8),
    ('batch_code', 9),
    ('program_opting', 10),
    ('institution', 11),
    ('hall_ticket_number', 12),
    ('registration_number', 13),
    ('abc_id', 14),
    ('nielit_registration_number', 999),
]


def apply_order(apps, order_list):
    FormSection = apps.get_model('dashboard', 'FormSection')
    FormFieldConfiguration = apps.get_model('dashboard', 'FormFieldConfiguration')

    section = FormSection.objects.filter(slug='education-details').first()
    if not section:
        return

    for field_name, display_order in order_list:
        FormFieldConfiguration.objects.filter(
            section=section, field_name=field_name
        ).update(display_order=display_order)


def reorder_forward(apps, schema_editor):
    apply_order(apps, NEW_EDUCATION_FIELD_ORDER)


def reorder_reverse(apps, schema_editor):
    apply_order(apps, OLD_EDUCATION_FIELD_ORDER)


class Migration(migrations.Migration):

    dependencies = [
        ('dashboard', '0006_formsection_formconfigurationversion_and_more'),
    ]

    operations = [
        migrations.RunPython(reorder_forward, reorder_reverse),
    ]
