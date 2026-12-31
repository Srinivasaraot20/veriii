# Generated manually for syncing masterdata rows with /registration/ UI

from django.db import migrations


COMMUNITY_TARGETS = [
    {
        'match_short': 'General',
        'match_names': ('General', 'General / सामान्य'),
        'name': 'General / सामान्य',
        'short_name': 'General',
        'display_order': 0,
        'is_active': True,
    },
    {
        'match_short': 'SC',
        'match_names': ('Scheduled Caste (SC)', 'Scheduled Caste / अनुसूचित जाति'),
        'name': 'Scheduled Caste / अनुसूचित जाति',
        'short_name': 'SC',
        'display_order': 1,
        'is_active': True,
    },
    {
        'match_short': 'ST',
        'match_names': ('Scheduled Tribe (ST)', 'Scheduled Tribe / अनुसूचित जनजाति'),
        'name': 'Scheduled Tribe / अनुसूचित जनजाति',
        'short_name': 'ST',
        'display_order': 2,
        'is_active': True,
    },
    {
        'match_short': 'OBC',
        'match_names': ('OBC', 'Other Backward Class / अन्य पिछड़ा वर्ग'),
        'name': 'Other Backward Class / अन्य पिछड़ा वर्ग',
        'short_name': 'OBC',
        'display_order': 3,
        'is_active': True,
    },
]


def sync_masterdata_forward(apps, schema_editor):
    Community = apps.get_model('masterdata', 'Community')
    Occupation = apps.get_model('masterdata', 'Occupation')

    for spec in COMMUNITY_TARGETS:
        obj = (
            Community.objects.filter(short_name=spec['match_short']).first()
            or Community.objects.filter(name__in=spec['match_names']).first()
        )
        if obj:
            obj.name = spec['name']
            obj.short_name = spec['short_name']
            obj.display_order = spec['display_order']
            obj.is_active = spec['is_active']
            obj.save(update_fields=['name', 'short_name', 'display_order', 'is_active'])
        else:
            Community.objects.create(
                name=spec['name'],
                short_name=spec['short_name'],
                display_order=spec['display_order'],
                is_active=spec['is_active'],
            )

    # Deactivate stray placeholder row in Occupation ('Choose') if present
    Occupation.objects.filter(name__iexact='Choose').update(is_active=False)


def sync_masterdata_backward(apps, schema_editor):
    Community = apps.get_model('masterdata', 'Community')
    Occupation = apps.get_model('masterdata', 'Occupation')

    reverse_specs = [
        ('General', 'General', 3),
        ('SC', 'Scheduled Caste (SC)', 0),
        ('ST', 'Scheduled Tribe (ST)', 1),
        ('OBC', 'OBC', 2),
    ]
    for short_name, old_name, old_order in reverse_specs:
        obj = Community.objects.filter(short_name=short_name).first()
        if obj:
            obj.name = old_name
            obj.display_order = old_order
            obj.save(update_fields=['name', 'display_order'])

    Occupation.objects.filter(name__iexact='Choose').update(is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ('masterdata', '0009_alter_masterdata_plural_labels'),
    ]

    operations = [
        migrations.RunPython(sync_masterdata_forward, sync_masterdata_backward),
    ]
