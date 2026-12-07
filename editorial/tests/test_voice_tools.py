"""§31 Fix 7 (owner, 1 Dec 2026): Community Voice management in the
website UI — list, manual create with card generation, edit, and the
Regenerate card button — behind the editorial desk's editor() gate.
Previously all of this existed only in the Django admin, with no
navigation leading to it.
"""
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import CommunityReport, CommunityVoicePost, Notification
from editorial.tests.helpers import general_member, media_director
from leadership.models import LGA, Zone


@override_settings(KPN_EDITORIAL_ENABLED=True)
class VoiceToolAccessTests(TestCase):
    def setUp(self):
        self.director = media_director('vt_director')
        self.member = general_member('vt_member')

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse('editorial:voice_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response.url)

    def test_general_member_cannot_open_voice_tools(self):
        self.client.force_login(self.member)
        for name in ('editorial:voice_list', 'editorial:voice_new'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 403, name)

    def test_director_can_open_list_and_create_form(self):
        self.client.force_login(self.director)
        self.assertEqual(
            self.client.get(reverse('editorial:voice_list')).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('editorial:voice_new')).status_code, 200)


@override_settings(KPN_EDITORIAL_ENABLED=True)
class VoiceToolFlowTests(TestCase):
    def setUp(self):
        self.director = media_director('vt_flow_director')
        self.member = general_member('vt_flow_member')
        zone = Zone.objects.create(name='Kebbi Central')
        self.lga = LGA.objects.create(name='Birnin Kebbi', zone=zone)
        self.client.force_login(self.director)
        self.category = CommunityReport.CATEGORY_CHOICES[0][0]

    def _create_payload(self, **overrides):
        payload = {
            'title': 'Voice: market women on prices',
            'body': 'Things are hard, but we keep going for our children.',
            'context': 'Original post by Hajiya Laraba on Facebook.',
            'attribution': 'Hajiya Laraba (@laraba)',
            'platform': 'FACEBOOK',
            'source_url': 'https://facebook.com/example/posts/77',
            'post_date': '2026-11-30',
            'category': self.category,
            'lga': str(self.lga.pk),
        }
        payload.update(overrides)
        return payload

    def test_create_publishes_post_with_card_and_sends_no_notification(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('editorial:voice_new'),
                                        self._create_payload())
        self.assertEqual(response.status_code, 302)
        post = CommunityVoicePost.objects.get()
        self.assertEqual(post.status, 'PUBLISHED')
        self.assertIsNotNone(post.published_at)
        self.assertTrue(post.is_summary)
        self.assertEqual(post.created_by, self.director)
        self.assertEqual(post.lga, self.lga)
        self.assertTrue(post.card_image)
        self.assertTrue(post.card_image.name.endswith('.png'))
        with post.card_image.open('rb') as handle:
            self.assertEqual(handle.read(8), b'\x89PNG\r\n\x1a\n')
        # §40: NEW_VOICE is off under the notification allow-list
        # (supersedes §31 Fix 1) — publishing sends no notification.
        self.assertFalse(Notification.objects.filter(
            user=self.member, event='NEW_VOICE', target_id=post.pk).exists())

    def test_edit_updates_record_and_regenerate_replaces_card(self):
        self.client.post(reverse('editorial:voice_new'),
                         self._create_payload())
        post = CommunityVoicePost.objects.get()
        with post.card_image.open('rb') as handle:
            original_card = handle.read()

        response = self.client.post(
            reverse('editorial:voice_edit', args=[post.pk]),
            self._create_payload(
                body='A completely different quote about school fees.'))
        self.assertEqual(response.status_code, 302)
        post.refresh_from_db()
        self.assertIn('school fees', post.body)
        # Saving alone does not touch the card; regeneration is explicit.
        with post.card_image.open('rb') as handle:
            self.assertEqual(handle.read(), original_card)

        response = self.client.post(
            reverse('editorial:voice_regenerate', args=[post.pk]))
        self.assertEqual(response.status_code, 302)
        post.refresh_from_db()
        self.assertTrue(post.card_image)
        with post.card_image.open('rb') as handle:
            self.assertNotEqual(handle.read(), original_card)

    def test_regenerate_requires_post(self):
        self.client.post(reverse('editorial:voice_new'),
                         self._create_payload())
        post = CommunityVoicePost.objects.get()
        response = self.client.get(
            reverse('editorial:voice_regenerate', args=[post.pk]))
        self.assertEqual(response.status_code, 405)
