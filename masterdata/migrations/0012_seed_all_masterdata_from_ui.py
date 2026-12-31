# Generated manually to seed all MASTERDATA tables from /registration/ UI

from datetime import date
from django.db import migrations


def seed_all_masterdata(apps, schema_editor):
    Gender = apps.get_model('masterdata', 'Gender')
    PhysicallyHandicappedOption = apps.get_model('masterdata', 'PhysicallyHandicappedOption')
    Program = apps.get_model('masterdata', 'Program')
    ApplyingQualification = apps.get_model('masterdata', 'ApplyingQualification')
    Qualification = apps.get_model('masterdata', 'Qualification')
    QualificationStream = apps.get_model('masterdata', 'QualificationStream')
    ModeOfQualification = apps.get_model('masterdata', 'ModeOfQualification')
    CompletionStatus = apps.get_model('masterdata', 'CompletionStatus')
    YearOfPassing = apps.get_model('masterdata', 'YearOfPassing')
    YearOfStudy = apps.get_model('masterdata', 'YearOfStudy')

    from registrations.constants import (
        EDUCATION_CONFIG,
        PROGRAM_APPLYING_QUALIFICATION_MAP,
        get_program_applying_qual_key,
    )
    from registrations.choices import APPLYING_QUALIFICATION_CHOICES

    # 1. Gender
    for idx, name in enumerate(['Male', 'Female', 'Other']):
        Gender.objects.get_or_create(
            name=name,
            defaults={'short_name': name, 'display_order': idx, 'is_active': True},
        )

    # 2. PhysicallyHandicappedOption
    for idx, name in enumerate(['Yes', 'No']):
        PhysicallyHandicappedOption.objects.get_or_create(
            name=name,
            defaults={'display_order': idx, 'is_active': True},
        )

    # 3. ModeOfQualification
    for idx, name in enumerate(['Full Time', 'Part Time', 'Distance', 'Online']):
        ModeOfQualification.objects.get_or_create(
            name=name,
            defaults={'display_order': idx, 'is_active': True},
        )

    # 4. CompletionStatus
    for idx, name in enumerate(['Ongoing', 'Completed']):
        CompletionStatus.objects.get_or_create(
            name=name,
            defaults={'display_order': idx, 'is_active': True},
        )

    # 5. YearOfStudy
    for idx, name in enumerate(['1st Year', '2nd Year', '3rd Year', '4th Year']):
        YearOfStudy.objects.get_or_create(
            name=name,
            defaults={'display_order': idx, 'is_active': True},
        )

    # 6. YearOfPassing (descending from current_year + 5 down to 1950)
    max_year = date.today().year + 5
    for idx, yr in enumerate(range(max_year, 1949, -1)):
        YearOfPassing.objects.get_or_create(
            year=yr,
            defaults={'name': str(yr), 'display_order': idx, 'is_active': True},
        )

    # 7. ApplyingQualification (per-program + default fallback)
    for prog in Program.objects.all():
        key = get_program_applying_qual_key(prog.name)
        if key and key in PROGRAM_APPLYING_QUALIFICATION_MAP:
            for idx, opt in enumerate(PROGRAM_APPLYING_QUALIFICATION_MAP[key]):
                ApplyingQualification.objects.get_or_create(
                    program=prog,
                    value=opt['value'],
                    defaults={
                        'name': opt['label'],
                        'display_order': idx,
                        'is_active': True,
                    },
                )

    for idx, (val, label) in enumerate(APPLYING_QUALIFICATION_CHOICES):
        ApplyingQualification.objects.get_or_create(
            program=None,
            value=val,
            defaults={
                'name': label,
                'display_order': idx,
                'is_active': True,
            },
        )

    # 8. QualificationStream (from EDUCATION_CONFIG)
    qual_by_name = {q.name: q for q in Qualification.objects.all()}
    for level_key, cfg in EDUCATION_CONFIG.items():
        for idx, branch in enumerate(cfg.get('branches', [])):
            QualificationStream.objects.get_or_create(
                education_level=level_key,
                name=branch,
                defaults={
                    'qualification': qual_by_name.get(branch),
                    'display_order': idx,
                    'is_active': True,
                },
            )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('masterdata', '0011_add_missing_masterdata_models'),
    ]

    operations = [
        migrations.RunPython(seed_all_masterdata, noop_reverse),
    ]
