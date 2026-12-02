"""§38 (2 Dec 2026): the Community Voice flows under production-like
settings — DEBUG=False with the manifest staticfiles storage — plus
the same flows with fontTools absent, the exact condition that made
the live desk approve-and-publish and the card Regenerate button
return the site's "Something Went Wrong" page.

Root cause (see core/tests/test_section38_voice_cards.py):
core.voice_cards imported fontTools, which was missing from
requirements.txt and therefore from the Render deployment.
"""
import sys

from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import CommunityVoicePost
from editorial import publish
from editorial.models import Item
from editorial.tests.helpers import general_member, media_director
from editorial.tests.test_master_agent import review_item, voice_draft
from leadership.models import LGA, Zone

LONG_SENTENCE = ('Wannan dogon rubutu ne game da matasa da baiwa da '
                 'kuma damar da suke bukata a gida. ')
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'


@override_settings(DEBUG=False, KPN_EDITORIAL_ENABLED=True)
class VoiceProductionFlowTests(TestCase):
    """Every voice flow the owner uses, with DEBUG=False."""

    def setUp(self):
        self.director = media_director('s38_director')
        self.member = general_member('s38_member')
        zone = Zone.objects.create(name='Kebbi Central')
        self.lga = LGA.objects.create(name='Birnin Kebbi', zone=zone)
        self.client.force_login(self.director)

    def _desk_publish(self, item):
        return self.client.post(
            reverse('editorial:action', args=[item.pk]),
            {'action': 'handoff', 'version': str(item.version),
             'confirmed': 'yes'})

    def _assert_card(self, post):
        self.assertTrue(post.card_image)
        with post.card_image.open('rb') as handle:
            self.assertEqual(handle.read(8), PNG_MAGIC)

    def test_desk_approve_and_publish_voice(self):
        item = review_item('VOICE', voice_draft(), 's38-voice-1',
                           source_url='https://facebook.com/example/posts/38')
        response = self._desk_publish(item)
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.state, 'APPLIED')
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self._assert_card(post)

    def test_desk_approve_and_publish_voice_long_body(self):
        # The voice-post-1 overflow case: a very long crafted quote
        # must still publish with its card, never error.
        item = review_item(
            'VOICE',
            voice_draft(title='Voice: a very long community statement',
                        body=LONG_SENTENCE * 120),
            's38-voice-long',
            source_url='https://facebook.com/example/posts/39')
        response = self._desk_publish(item)
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.state, 'APPLIED')
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self._assert_card(post)

    def test_brain_publish_voice(self):
        item = review_item('VOICE', voice_draft(), 's38-voice-brain',
                           source_url='https://facebook.com/example/posts/40')
        result = publish.publish_brain_item(item)
        self.assertTrue(result['published'])
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self._assert_card(post)

    def test_voice_list_and_edit_pages_load(self):
        post = CommunityVoicePost.objects.create(
            title='Existing voice', body='A short quote.',
            attribution='Aisha Bello (@aishabello)', platform='FACEBOOK',
            source_url='https://facebook.com/example/posts/41',
            category='COMMUNITY', status='PUBLISHED')
        self.assertEqual(
            self.client.get(reverse('editorial:voice_list')).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse('editorial:voice_edit', args=[post.pk])).status_code,
            200)

    def test_voice_new_then_regenerate_replaces_card(self):
        payload = {
            'title': 'Voice: market women on prices',
            'body': 'Things are hard, but we keep going for our children.',
            'context': 'Original post by Hajiya Laraba on Facebook.',
            'attribution': 'Hajiya Laraba (@laraba)',
            'platform': 'FACEBOOK',
            'source_url': 'https://facebook.com/example/posts/42',
            'post_date': '2026-11-30',
            'category': 'COMMUNITY',
            'lga': str(self.lga.pk),
        }
        response = self.client.post(reverse('editorial:voice_new'), payload)
        self.assertEqual(response.status_code, 302)
        post = CommunityVoicePost.objects.get()
        self._assert_card(post)
        with post.card_image.open('rb') as handle:
            original_card = handle.read()

        payload['body'] = 'A completely different quote about school fees.'
        response = self.client.post(
            reverse('editorial:voice_edit', args=[post.pk]), payload)
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse('editorial:voice_regenerate', args=[post.pk]))
        self.assertEqual(response.status_code, 302)
        post.refresh_from_db()
        self._assert_card(post)
        with post.card_image.open('rb') as handle:
            self.assertNotEqual(handle.read(), original_card)


@override_settings(DEBUG=False, KPN_EDITORIAL_ENABLED=True)
class VoiceFlowsWithoutFontToolsTests(TestCase):
    """The live failure condition, end to end: fontTools absent.

    setUp poisons fontTools in sys.modules and evicts the already
    imported renderer, so the views' lazy ``from core.voice_cards
    import render_card`` re-imports it exactly as a Render worker
    without the package would. tearDown restores the real modules.
    """

    def setUp(self):
        self.director = media_director('s38_nf_director')
        general_member('s38_nf_member')
        zone = Zone.objects.create(name='Kebbi Central')
        LGA.objects.create(name='Birnin Kebbi', zone=zone)
        self.client.force_login(self.director)
        self._saved = {}
        for name in ('fontTools', 'fontTools.ttLib', 'core.voice_cards'):
            self._saved[name] = sys.modules.get(name)
        sys.modules['fontTools'] = None
        sys.modules['fontTools.ttLib'] = None
        sys.modules.pop('core.voice_cards', None)

    def tearDown(self):
        for name, module in self._saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def test_desk_approve_and_publish_voice_without_fonttools(self):
        item = review_item('VOICE', voice_draft(), 's38-nf-voice-1',
                           source_url='https://facebook.com/example/posts/43')
        response = self.client.post(
            reverse('editorial:action', args=[item.pk]),
            {'action': 'handoff', 'version': str(item.version),
             'confirmed': 'yes'})
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.state, 'APPLIED')
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self.assertTrue(post.card_image)
        with post.card_image.open('rb') as handle:
            self.assertEqual(handle.read(8), PNG_MAGIC)

    def test_regenerate_card_without_fonttools(self):
        post = CommunityVoicePost.objects.create(
            title='Existing voice', body='A short quote.',
            attribution='Aisha Bello (@aishabello)', platform='FACEBOOK',
            source_url='https://facebook.com/example/posts/44',
            category='COMMUNITY', status='PUBLISHED')
        response = self.client.post(
            reverse('editorial:voice_regenerate', args=[post.pk]))
        self.assertEqual(response.status_code, 302)
        post.refresh_from_db()
        self.assertTrue(post.card_image)
        with post.card_image.open('rb') as handle:
            self.assertEqual(handle.read(8), PNG_MAGIC)

    def test_brain_publish_voice_without_fonttools(self):
        item = review_item('VOICE', voice_draft(), 's38-nf-voice-2',
                           source_url='https://facebook.com/example/posts/45')
        result = publish.publish_brain_item(item)
        self.assertTrue(result['published'])
        self.assertTrue(
            CommunityVoicePost.objects.filter(status='PUBLISHED').exists())
