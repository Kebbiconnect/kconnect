"""Owner-scoped notification archiving (§31 Fix 6).

POST /api/v1/notifications/<pk>/archive/ flags only the requesting
member's own copy as archived; archived notifications leave the list
endpoint (and unread counts) by default but are not deleted. Another
member's notification id is a 404. Mirrors the §28 delete tests.
"""
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Notification
from staff.models import User


class NotificationArchiveTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username='archive_owner', password='<redacted>',
            email='aowner@example.invalid', phone='archive-owner',
            role='GENERAL', status='VERIFIED')
        self.other = User.objects.create_user(
            username='archive_other', password='<redacted>',
            email='aother@example.invalid', phone='archive-other',
            role='GENERAL', status='VERIFIED')

    def url(self, pk):
        return f'/api/v1/notifications/{pk}/archive/'

    def test_owner_archives_own_notification(self):
        note = Notification.objects.create(
            user=self.owner, title='Your copy', message='For the owner only')
        keep = Notification.objects.create(
            user=self.owner, title='Keep me', message='Stays visible')
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url(note.pk))
        self.assertEqual(response.status_code, 204)
        note.refresh_from_db()
        self.assertTrue(note.is_archived)
        # Archived rows still exist; they just leave the inbox.
        self.assertTrue(Notification.objects.filter(pk=note.pk).exists())
        listing = self.client.get('/api/v1/notifications/')
        self.assertEqual(listing.status_code, 200)
        ids = [row['id'] for row in listing.data['results']]
        self.assertNotIn(note.pk, ids)
        self.assertIn(keep.pk, ids)

    def test_archiving_is_idempotent(self):
        note = Notification.objects.create(
            user=self.owner, title='Twice', message='Archive me twice')
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(self.url(note.pk)).status_code, 204)
        self.assertEqual(self.client.post(self.url(note.pk)).status_code, 204)
        note.refresh_from_db()
        self.assertTrue(note.is_archived)

    def test_other_users_notification_is_404_and_intact(self):
        note = Notification.objects.create(
            user=self.other, title='Not yours', message='Belongs to someone else')
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url(note.pk))
        self.assertEqual(response.status_code, 404)
        note.refresh_from_db()
        self.assertFalse(note.is_archived)

    def test_unauthenticated_cannot_archive(self):
        note = Notification.objects.create(
            user=self.owner, title='Signed out', message='No session')
        response = self.client.post(self.url(note.pk))
        self.assertIn(response.status_code, (401, 403))
        note.refresh_from_db()
        self.assertFalse(note.is_archived)

    def test_missing_notification_is_404(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.url(999999))
        self.assertEqual(response.status_code, 404)
