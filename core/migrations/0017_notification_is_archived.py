# §31 (owner, 1 Dec 2026): notification archiving. Archived copies
# leave the recipient's inbox (list endpoints, unread counts) without
# being deleted, backing the app's long-press multi-select Archive
# action (POST /api/v1/notifications/<pk>/archive/).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0016_communityvoicepost'),
    ]

    operations = [
        migrations.AddField(
            model_name='notification',
            name='is_archived',
            field=models.BooleanField(default=False),
        ),
    ]
