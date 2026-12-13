from django.db import migrations, models

from ._seat_integrity import install_guard


class Migration(migrations.Migration):
    """§62: record the registration channel (web/app/browser/unknown).

    Adding a column rebuilds the table on SQLite and drops the
    verified-seat guard triggers, so reinstall the guard afterwards
    (same pattern as 0016; idempotent on PostgreSQL).
    """

    dependencies = [
        ('staff', '0024_privacypolicyacceptance_code_of_conduct_version'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='registration_source',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
        migrations.RunPython(install_guard, migrations.RunPython.noop),
    ]
