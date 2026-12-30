from django.db import migrations


def seed_stream_courses(apps, schema_editor):
    Qualification = apps.get_model('masterdata', 'Qualification')
    from registrations.constants import QUALIFICATION_STREAM_COURSES

    order = 1000
    for group_key in ('btech', 'diploma', 'degree'):
        for course_name in QUALIFICATION_STREAM_COURSES.get(group_key, []):
            order += 1
            obj, created = Qualification.objects.get_or_create(
                name=course_name,
                defaults={
                    'is_active': True,
                    'display_order': order,
                },
            )
            if not created and not obj.is_active:
                obj.is_active = True
                obj.save(update_fields=['is_active'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('masterdata', '0006_seed_educational_institutions'),
    ]

    operations = [
        migrations.RunPython(seed_stream_courses, noop_reverse),
    ]
