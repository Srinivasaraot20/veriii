from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('registrations', '0019_add_nielit_registration_number'),
    ]

    operations = [
        migrations.AddField(
            model_name='studentapplication',
            name='parent_consent_relation',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
        migrations.AddField(
            model_name='studentapplication',
            name='parent_consent_provider_name',
            field=models.CharField(blank=True, default='', max_length=150),
        ),
        migrations.AddField(
            model_name='studentapplication',
            name='parent_consent_auth_mode',
            field=models.CharField(blank=True, default='', max_length=30),
        ),
        migrations.AddField(
            model_name='studentapplication',
            name='parent_consent_auth_id',
            field=models.CharField(blank=True, default='', max_length=30),
        ),
    ]
