"""§49 (owner report, 10 Dec 2026): "The editorial brain keeps crashing
if muse want to auto publish news."

Root cause reproduced here: _attach_image() saved the featured image to
media storage with no error handling inside the atomic publish, so any
storage failure escaped as an unhandled exception — a 500 from
publish-item, and on the auto-publish-on-submit path a rollback that
lost the whole submission. The fix: an image that was supplied but
cannot be attached fails the publish cleanly with a stable BrainError
code, the item stays in REVIEW with its draft intact for retry, and no
article is left half-published (owner's 7 Dec 2026 rule: news must
carry a real image — never publish imageless because the upload died).
"""
import base64
import io
import json
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from campaigns.models import Campaign
from core.models import CommunityVoicePost
from editorial import publish, services
from editorial.brain import BrainError
from editorial.models import Item
from editorial.tests.helpers import media_director

TOKEN = 'test-brain-token-with-at-least-32-characters'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}


def image_b64(fmt='PNG'):
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (64, 64), 'green').save(buffer, format=fmt)
    return base64.b64encode(buffer.getvalue()).decode()


def failing_storage(model, field_name):
    """Patch the model field's storage so every save raises, the way a
    Cloudinary outage / rejected upload does in production."""
    storage = model._meta.get_field(field_name).storage
    return mock.patch.object(
        storage, 'save', side_effect=RuntimeError('storage unavailable'))


NEWS_DRAFT = {
    'title': 'Kebbi market reopens after repairs',
    'body': 'A market in Kebbi reopened today after repairs.',
    'category': 'POLITICS',
    'what_happened': 'The market reopened.',
    'where_and_when': 'Birnin Kebbi, today.',
    'why_it_matters': 'Traders can return to their stalls.',
    'verification_note': 'Confirmed by the market association.',
}


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class AutoPublishImageCrashTests(TestCase):
    def setUp(self):
        self.director = media_director('s49_director')

    def _submit(self, draft, url='https://example.com/s49-market'):
        return self.client.post(
            reverse('editorial:brain_submit_item'),
            data=json.dumps({
                'kind': 'NEWS', 'title': draft['title'], 'source_url': url,
                'source_name': 'Example News',
                'text': 'A market in Kebbi reopened.', 'draft': draft}),
            content_type='application/json', **AUTH)

    def test_storage_failure_on_auto_publish_is_clean_and_keeps_submission(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64())
        with failing_storage(Campaign, 'featured_image'):
            response = self._submit(draft)
        # Not a 500, and the submission is not lost: accepted, held in
        # REVIEW with a stable code the brain can act on.
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertFalse(body['published'])
        self.assertEqual(body['publish_error'], 'image_attach_failed')
        self.assertEqual(body['state'], 'REVIEW')
        self.assertFalse(Campaign.objects.exists())
        item = Item.objects.get(pk=body['item_id'])
        self.assertEqual(item.state, 'REVIEW')
        self.assertEqual(item.draft['image_base64'], draft['image_base64'])
        self.assertEqual(item.draft['what_happened'], NEWS_DRAFT['what_happened'])

    @override_settings(MEDIA_ROOT='/tmp/kpn-test-media')
    def test_retry_after_storage_failure_publishes_with_image(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64('JPEG'))
        with failing_storage(Campaign, 'featured_image'):
            first = self._submit(draft, url='https://example.com/s49-retry')
        self.assertFalse(first.json()['published'])
        item_id = first.json()['item_id']
        # Storage healthy again: publish-item retries the same draft.
        response = self.client.post(
            reverse('editorial:brain_publish_item'),
            data=json.dumps({'item_id': item_id}),
            content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['published'])
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertTrue(article.featured_image)
        self.assertEqual(article.category, 'POLITICS')
        self.assertEqual(article.what_happened, NEWS_DRAFT['what_happened'])
        self.assertEqual(article.verification_note, NEWS_DRAFT['verification_note'])

    def test_publish_item_storage_failure_is_400_not_500(self):
        item = Item.objects.create(
            key='s49-pub-item', kind='NEWS', title=NEWS_DRAFT['title'],
            state='REVIEW', source_url='https://example.com/s49-item',
            original={'title': NEWS_DRAFT['title'], 'text': 'E',
                      'source_url': 'https://example.com/s49-item'},
            draft=dict(NEWS_DRAFT, image_base64=image_b64()))
        with failing_storage(Campaign, 'featured_image'):
            response = self.client.post(
                reverse('editorial:brain_publish_item'),
                data=json.dumps({'item_id': item.pk}),
                content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'image_attach_failed')
        item.refresh_from_db()
        self.assertEqual(item.state, 'REVIEW')
        self.assertFalse(Campaign.objects.exists())

    def test_failed_image_download_holds_story_instead_of_imageless(self):
        draft = dict(NEWS_DRAFT, image_url='https://example.com/missing.png')
        with mock.patch.object(publish.requests, 'get',
                               side_effect=RuntimeError('boom')):
            response = self._submit(draft, url='https://example.com/s49-dl')
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertFalse(body['published'])
        self.assertEqual(body['publish_error'], 'image_download_failed')
        self.assertEqual(body['state'], 'REVIEW')
        self.assertFalse(Campaign.objects.exists())

    def test_undecodable_image_base64_holds_story_cleanly(self):
        draft = dict(NEWS_DRAFT, image_base64='!!!not-base64!!!')
        response = self._submit(draft, url='https://example.com/s49-b64')
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()['published'])
        self.assertEqual(response.json()['publish_error'],
                         'image_base64_undecodable')
        self.assertFalse(Campaign.objects.exists())

    @override_settings(MEDIA_ROOT='/tmp/kpn-test-media')
    def test_data_uri_and_wrapped_base64_image_publishes(self):
        # Brains commonly send a data: URI or line-wrapped base64; both
        # must attach instead of failing the publish.
        raw = image_b64('JPEG')
        wrapped = '\n'.join(raw[i:i + 40] for i in range(0, len(raw), 40))
        draft = dict(NEWS_DRAFT,
                     image_base64=f'data:image/jpeg;base64,{wrapped}')
        response = self._submit(draft, url='https://example.com/s49-datauri')
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['published'])
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertTrue(article.featured_image)

    def test_malformed_draft_is_clean_rejection_not_crash(self):
        response = self.client.post(
            reverse('editorial:brain_submit_item'),
            data=json.dumps({
                'kind': 'NEWS', 'title': 'Some story title here',
                'source_url': 'https://example.com/s49-malformed',
                'source_name': 'Example', 'text': 'Evidence text.',
                'draft': 'not-an-object'}),
            content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'invalid_draft_object')
        self.assertFalse(Item.objects.exists())


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class OtherKindsImageCrashTests(TestCase):
    """The same hardening on every publish path that attaches an image."""

    def setUp(self):
        self.director = media_director('s49_kinds_director')

    def test_signal_storage_failure_is_clean_brain_error(self):
        item = Item.objects.create(
            key='s49-signal', kind='SIGNAL', title='Dry season signal',
            state='REVIEW', source_url='https://example.com/s49-signal',
            original={'title': 'Dry season signal', 'text': 'E',
                      'source_url': 'https://example.com/s49-signal'},
            draft={'title': 'Dry season signal',
                   'body': ('Evidence: wells are dropping.\n'
                            'Interpretation: pressure is building.\n'
                            'What is unknown: rainfall.\n'
                            'What to watch: borehole queues.'),
                   'category': 'GENERAL',
                   'signal_category': 'AGRICULTURE_FOOD',
                   'signal_confidence': 'EMERGING',
                   'signal_observation': 'Wells are dropping.',
                   'image_base64': image_b64()})
        with failing_storage(Campaign, 'featured_image'):
            with self.assertRaises(BrainError) as ctx:
                publish.publish_brain_item(item)
        self.assertEqual(ctx.exception.code, 'image_attach_failed')
        item.refresh_from_db()
        self.assertEqual(item.state, 'REVIEW')
        self.assertFalse(Campaign.objects.exists())

    def test_impact_storage_failure_is_clean_brain_error(self):
        item = Item.objects.create(
            key='s49-impact', kind='IMPACT', title='A family story',
            state='REVIEW', source_url='https://example.com/s49-impact',
            original={'title': 'A family story', 'text': 'E',
                      'source_url': 'https://example.com/s49-impact'},
            draft={'title': 'A family story', 'body': 'Their story.',
                   'category': 'GENERAL', 'consent_confirmed': True,
                   'consent_basis': 'WRITTEN',
                   'image_base64': image_b64()})
        with failing_storage(Campaign, 'featured_image'):
            with self.assertRaises(BrainError) as ctx:
                publish.publish_brain_item(item)
        self.assertEqual(ctx.exception.code, 'image_attach_failed')
        item.refresh_from_db()
        self.assertEqual(item.state, 'REVIEW')
        self.assertFalse(Campaign.objects.exists())

    def test_voice_card_storage_failure_is_clean_brain_error(self):
        item = Item.objects.create(
            key='s49-voice', kind='VOICE', title='A resident speaks',
            state='REVIEW', source_url='https://example.com/s49-voice-post',
            original={'title': 'A resident speaks', 'text': 'E',
                      'source_url': 'https://example.com/s49-voice-post'},
            draft={'title': 'A resident speaks',
                   'body': '"We need water in our area."',
                   'category': 'COMMUNITY', 'author': 'A Resident',
                   'platform': 'FACEBOOK',
                   'location_details': 'Birnin Kebbi'})
        with failing_storage(CommunityVoicePost, 'card_image'):
            with self.assertRaises(BrainError) as ctx:
                publish.publish_brain_item(item)
        self.assertEqual(ctx.exception.code, 'image_attach_failed')
        item.refresh_from_db()
        self.assertEqual(item.state, 'REVIEW')
        self.assertFalse(CommunityVoicePost.objects.exists())


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class DeskHandoffImageTests(TestCase):
    """The desk NEWS handoff never attached the draft image at all, and
    a desk edit silently dropped it from the draft."""

    def setUp(self):
        self.director = media_director('s49_desk_director')
        self.item = Item.objects.create(
            key='s49-desk', kind='NEWS', title=NEWS_DRAFT['title'],
            state='REVIEW', source_url='https://example.com/s49-desk',
            original={'title': NEWS_DRAFT['title'], 'text': 'E',
                      'source_url': 'https://example.com/s49-desk'},
            draft=dict(NEWS_DRAFT, image_base64=image_b64()))

    def test_desk_edit_preserves_draft_image(self):
        data = {k: v for k, v in NEWS_DRAFT.items()}
        services.save_review(self.director, self.item.pk, data,
                             self.item.version)
        self.item.refresh_from_db()
        self.assertIn('image_base64', self.item.draft)

    @override_settings(MEDIA_ROOT='/tmp/kpn-test-media')
    def test_desk_handoff_attaches_image(self):
        services.act(self.director, self.item.pk, 'handoff',
                     self.item.version, confirmed=True)
        self.item.refresh_from_db()
        self.assertTrue(self.item.article.featured_image)

    def test_desk_handoff_storage_failure_is_clean_and_keeps_item(self):
        with failing_storage(Campaign, 'featured_image'):
            with self.assertRaises(ValidationError):
                services.act(self.director, self.item.pk, 'handoff',
                             self.item.version, confirmed=True)
        self.item.refresh_from_db()
        self.assertEqual(self.item.state, 'REVIEW')
        self.assertFalse(Campaign.objects.exists())
