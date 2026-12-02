from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('leadership', '0004_fix_role_titles'),
    ]

    operations = [
        migrations.AddField(
            model_name='roledefinition',
            name='official_email',
            field=models.EmailField(blank=True, db_default='', default='', max_length=254),
        ),
    ]
