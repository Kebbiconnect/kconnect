# §31 (owner, 1 Dec 2026): dismissal becomes its own membership
# status. Until now every dismiss/reject flow landed on SUSPENDED, so
# a dismissed member still appeared in member lists as a suspended
# member. DISMISSED is terminal for list visibility: member lists
# exclude it (and REJECTED), and dismissed accounts are inactive, so
# they cannot sign in. Records are kept for audit — nothing is
# hard-deleted.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('staff', '0019_announcement_tier_scopes'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='status',
            field=models.CharField(choices=[('PENDING', 'Pending'), ('UNDER_REVIEW', 'Under Review'), ('VERIFIED', 'Verified'), ('REJECTED', 'Rejected'), ('SUSPENDED', 'Suspended'), ('DISMISSED', 'Dismissed')], default='PENDING', max_length=20),
        ),
    ]
