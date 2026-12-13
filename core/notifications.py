"""Shared in-app and Android push notification service.

§40 (owner, 6 Dec 2026): the notification allow-list is enforced
here, at the one central door every notification passes through.
Only the events in ``ALLOWED_EVENTS`` may notify — in-app and push
alike; anything else is dropped silently (no row, no push). Allowed:
task available + the two task reminders, member applications for
responsible roles and their approval/decision, announcements,
meetings and events created, and the report-flow notifications to
the receiving officers. Newsroom, Opportunities and Community Voice
publish notifications are OFF, as is everything else not listed.
"""
from core.models import Notification
from django.db import transaction

ALLOWED_EVENTS = frozenset({
    'TASK_AVAILABLE',
    'TASK_REMINDER',
    'MEMBER_APPLIED',
    'MEMBER_APPROVED',
    'ANNOUNCEMENT',
    'NEW_EVENT',
    'REPORT_SUBMITTED',
    'REPORT_REVIEWED',
})


def event_allowed(event):
    return event in ALLOWED_EVENTS

def _push(notification):
    try:
        # Suppress a callback if its notification was deleted before commit.
        if not Notification.objects.filter(pk=notification.pk).exists():
            return
        from rest_api.push import send_to_devices
        send_to_devices(notification.user.devices, title=notification.title, body=notification.message,
                        data={'notification_id':notification.id,'event':notification.event,
                              'target_type':notification.target_type,'target_id':notification.target_id,
                              'route':notification.link})
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Notification push dispatch failed')

def notify(user, notif_type='INFO', title='', message='', link='', event='INFO', target_type='', target_id=None, push=True):
    if not event_allowed(event):
        return None
    notification=Notification.objects.create(user=user,notif_type=notif_type,event=event,target_type=target_type,
        target_id=target_id,title=title,message=message,link=link)
    if push:transaction.on_commit(lambda: _push(notification))
    return notification

def notify_many(users, notif_type='INFO', title='', message='', link='', event='INFO', target_type='', target_id=None, push=True):
    if not event_allowed(event):
        return []
    notifications=Notification.objects.bulk_create([Notification(user=u,notif_type=notif_type,event=event,
        target_type=target_type,target_id=target_id,title=title,message=message,link=link) for u in users])
    if push:
        for notification in notifications:
            transaction.on_commit(lambda item=notification: _push(item))
    return notifications

def notify_all_members(event, title, message, link='', target_type='', target_id=None, exclude_user_id=None):
    """Notify every verified member (in-app + push) — used when new
    public content is published (owner request, 27 Nov 2026: the app
    should notify all members when a news story or an opportunity is
    posted). Mirrors the announcements fan-out pattern. A failure here
    must never break the publish that triggered it."""
    # §63: check the allow-list BEFORE loading members. Publish events
    # (NEW_ARTICLE etc.) are not allow-listed, so every publish used
    # to read every verified member as a full row from Neon for a
    # notification that was always discarded.
    if not event_allowed(event):
        return []
    try:
        from staff.models import User
        users = list(User.objects.filter(status='VERIFIED', is_active=True, is_superuser=False).exclude(pk=exclude_user_id).only('id'))
        if users:
            return notify_many(users, 'INFO', title, message, link=link, event=event,
                               target_type=target_type, target_id=target_id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('notify_all_members failed for event=%s', event)
    return []
