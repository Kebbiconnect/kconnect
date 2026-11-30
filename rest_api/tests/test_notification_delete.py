"""Recipient-scoped notification deletion (§28).

DELETE /api/v1/notifications/<pk>/delete/ removes only the requesting
member's own copy. Another member's notification id is a 404 and the
row survives; a second member's copy of the same event is untouched.
"""
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Notification
from staff.models import User


class NotificationDeleteTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username='delete_owner', password='<redacted>',
            email='owner@example.invalid', phone='delete-owner',
            role='GENERAL', status='VERIFIED')
        self.other = User.objects.create_user(
            username='delete_other', password='<redacted>',
            email='other@example.invalid', phone='delete-other',
            role='GENERAL', status='VERIFIED')

    def url(self, pk):
        return f'/api/v1/notifications/{pk}/delete/'

    def test_owner_deletes_own_notification(self):
        note = Notification.objects.create(
            user=self.owner, title='Your copy', message='For the owner only')
        self.client.force_authenticate(self.owner)
        response = self.client.delete(self.url(note.pk))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Notification.objects.filter(pk=note.pk).exists())
        listing = self.client.get('/api/v1/notifications/')
        self.assertEqual(listing.status_code, 200)
        ids = [row['id'] for row in listing.data['results']]
        self.assertNotIn(note.pk, ids)

    def test_other_users_notification_is_404_and_intact(self):
        note = Notification.objects.create(
            user=self.other, title='Not yours', message='Belongs to someone else')
        self.client.force_authenticate(self.owner)
        response = self.client.delete(self.url(note.pk))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Notification.objects.filter(pk=note.pk).exists())

    def test_unauthenticated_cannot_delete(self):
        note = Notification.objects.create(
            user=self.owner, title='Signed out', message='No session')
        response = self.client.delete(self.url(note.pk))
        self.assertIn(response.status_code, (401, 403))
        self.assertTrue(Notification.objects.filter(pk=note.pk).exists())

    def test_deleting_one_copy_leaves_the_other_recipients_copy(self):
        mine = Notification.objects.create(
            user=self.owner, event='NEW_ARTICLE', target_id=42,
            title='Same story', message='Fan-out copy for the owner')
        theirs = Notification.objects.create(
            user=self.other, event='NEW_ARTICLE', target_id=42,
            title='Same story', message='Fan-out copy for the other member')
        self.client.force_authenticate(self.owner)
        response = self.client.delete(self.url(mine.pk))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Notification.objects.filter(pk=mine.pk).exists())
        self.assertTrue(Notification.objects.filter(pk=theirs.pk).exists())

    def test_missing_notification_is_404(self):
        self.client.force_authenticate(self.owner)
        response = self.client.delete(self.url(999999))
        self.assertEqual(response.status_code, 404)
