"""Recipient-scoped inbox queries shared by website and native API."""
from django.db.models import Q
from core.models import Notification
from staff.models import Announcement


def visible_notifications(user, include_archived=False):
    # Keep legacy notices without reliable target metadata. Never match by title.
    orphaned = (
        Q(event='ANNOUNCEMENT', target_type='announcement', target_id__isnull=False)
        & ~Q(target_id__in=Announcement.objects.values('pk'))
    )
    rows = Notification.objects.filter(user=user).exclude(orphaned)
    if not include_archived:
        # §31: archived copies are out of the inbox — list, unread
        # counts and the bell all read through here.
        rows = rows.filter(is_archived=False)
    return rows
