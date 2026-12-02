from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0017_notification_is_archived')]
    operations = [
        migrations.AddField(
            model_name='communityreport',
            name='reference',
            field=models.CharField(blank=True, db_index=True,
                                   help_text='Non-guessable reference shown to the reporter on submission',
                                   max_length=32, null=True, unique=True),
        ),
    ]
