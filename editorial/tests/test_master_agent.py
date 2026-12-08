"""Master Agent programme (29 Nov 2026): multi-LGA news, Community
Voice backend, Future Signal gate/structure, Human Impact kind."""
import json

from django.test import TestCase, override_settings
from django.urls import reverse

from campaigns.models import Campaign
from core.models import CommunityReport, CommunityVoicePost
from editorial import brain
from editorial.brain import BrainError
from editorial.models import Item
from editorial.publish import duplicate_conflict, publish_brain_item
from editorial.services import act
from editorial.tests.helpers import media_director
from intelligence.models import ArticleLocation
from leadership.models import LGA, Zone
from story_intelligence.models import StoryProfile

TOKEN = 'master-agent-test-token'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}
SIGNAL_BODY = ('Evidence: Borehole queues are lengthening.\n'
               'Interpretation: Demand is rising faster than repairs.\n'
               'What is unknown: Whether this is demand growth or pump failure.\n'
               'What to watch: Repair announcements over the next month.')


def signal_draft(**overrides):
    draft = {
        'title': 'Dry season water pressure is building',
        'body': SIGNAL_BODY, 'category': 'ENVIRONMENT',
        'signal_category': 'HEALTH_SOCIAL', 'signal_confidence': 'DEVELOPING',
        'signal_observation': 'Longer borehole queues in several LGAs.',
        'why_it_matters': 'Water pressure affects health and schooling.',
    }
    draft.update(overrides)
    return draft


def voice_draft(**overrides):
    draft = {
        'title': 'Voice: youth on jobs in Birnin Kebbi',
        'body': '"We are ready to work. What we need is a chance to prove it."',
        'category': 'YOUTH', 'author': 'Aisha Bello (@aishabello)',
        'platform': 'FACEBOOK', 'location_details': 'Birnin Kebbi, Kebbi State',
        'lga': 'Birnin Kebbi',
        'why_it_matters': 'Youth employment is a standing civic concern.',
    }
    draft.update(overrides)
    return draft


def review_item(kind, draft, key, source_url='https://example.com/src'):
    return Item.objects.create(
        key=key, kind=kind, title=draft['title'], state='REVIEW',
        source_url=source_url,
        original={'title': draft['title'], 'text': 'Evidence',
                  'source_url': source_url},
        draft=draft)


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class MultiLgaTests(TestCase):
    def setUp(self):
        self.director = media_director('ma_director')
        zone = Zone.objects.create(name='Kebbi Central')
        self.bk = LGA.objects.create(name='Birnin Kebbi', zone=zone)
        self.argungu = LGA.objects.create(name='Argungu', zone=zone)
        self.jega = LGA.objects.create(name='Jega', zone=zone)

    def _post_news(self, draft, url):
        return self.client.post(reverse('editorial:brain_submit_item'),
                                data=json.dumps({
                                    'kind': 'NEWS', 'title': draft['title'],
                                    'source_url': url, 'source_name': 'Example',
                                    'text': 'Evidence text.', 'draft': draft}),
                                content_type='application/json', **AUTH)

    def test_multi_lga_publish_creates_brain_rows_for_additional_lgas(self):
        response = self._post_news(
            {'title': 'Road works span three Kebbi LGAs this month',
             'body': 'Works are under way.', 'category': 'GENERAL',
             'lga': 'Birnin Kebbi', 'lgas': ['Birnin Kebbi', 'Argungu', 'Jega']},
            'https://example.com/multi-lga')
        self.assertEqual(response.status_code, 201, response.content[:400])
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertEqual(article.lga, self.bk)
        brain_rows = ArticleLocation.objects.filter(article=article, kind='BRAIN')
        self.assertEqual({row.lga for row in brain_rows}, {self.argungu, self.jega})
        # The primary LGA is linked by the article-field mirror, as today.
        self.assertTrue(ArticleLocation.objects.filter(
            article=article, lga=self.bk, kind='ARTICLE').exists())

    def test_multi_lga_first_of_list_is_primary_when_no_lga(self):
        item = review_item('NEWS', {
            'title': 'Flooding affects Argungu and Jega farmland',
            'body': 'Farms were flooded.', 'category': 'AGRICULTURE',
            'lgas': ['Argungu', 'Jega']}, 'ma-multi-2')
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        article = Campaign.objects.get(slug=result['slug'])
        self.assertEqual(article.lga, self.argungu)
        self.assertTrue(ArticleLocation.objects.filter(
            article=article, lga=self.jega, kind='BRAIN').exists())

    def test_single_lga_behaviour_unchanged(self):
        response = self._post_news(
            {'title': 'Birnin Kebbi market reopens after repairs',
             'body': 'The market reopened.', 'category': 'MARKETS',
             'lga': 'Birnin Kebbi'}, 'https://example.com/single-lga')
        self.assertEqual(response.status_code, 201, response.content[:400])
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertEqual(article.lga, self.bk)
        self.assertFalse(ArticleLocation.objects.filter(
            article=article, kind='BRAIN').exists())
        self.assertTrue(ArticleLocation.objects.filter(
            article=article, lga=self.bk, kind='ARTICLE').exists())

    def test_statewide_story_has_no_location_rows(self):
        response = self._post_news(
            {'title': 'Kebbi State announces new school calendar',
             'body': 'The calendar was announced.', 'category': 'EDUCATION'},
            'https://example.com/statewide')
        self.assertEqual(response.status_code, 201, response.content[:400])
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertIsNone(article.lga)
        self.assertFalse(ArticleLocation.objects.filter(article=article).exists())

    def test_unknown_lga_in_list_rejected(self):
        response = self._post_news(
            {'title': 'A story naming a place that is not an LGA',
             'body': 'Body text.', 'category': 'GENERAL',
             'lgas': ['Birnin Kebbi', 'Atlantis']},
            'https://example.com/bad-lga')
        self.assertEqual(response.status_code, 400)
        self.assertIn('invalid_lga', response.content.decode())


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class VoiceBackendTests(TestCase):
    def setUp(self):
        self.director = media_director('ma_voice_director')
        zone = Zone.objects.create(name='Kebbi Central')
        self.lga = LGA.objects.create(name='Birnin Kebbi', zone=zone)

    def test_voice_never_auto_publishes(self):
        response = self.client.post(reverse('editorial:brain_submit_item'),
                                    data=json.dumps({
                                        'kind': 'VOICE', 'title': 'Voice: jobs',
                                        'source_url': 'https://facebook.com/example/posts/1',
                                        'source_name': 'Facebook', 'text': 'Post text.',
                                        'draft': voice_draft()}),
                                    content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 201, response.content[:400])
        item = Item.objects.get(pk=response.json()['item_id'])
        self.assertEqual(item.state, 'REVIEW')
        self.assertTrue(item.draft)
        self.assertFalse(CommunityVoicePost.objects.exists())
        self.assertFalse(CommunityReport.objects.exists())

    def test_desk_handoff_creates_post_with_real_card(self):
        item = review_item('VOICE', voice_draft(), 'ma-voice-1',
                           source_url='https://facebook.com/example/posts/2')
        result = act(self.director, item.pk, 'handoff', item.version, confirmed=True)
        self.assertEqual(result.state, 'APPLIED')  # §31: published = reviewed
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self.assertIn('ready to work', post.body)
        self.assertEqual(post.attribution, 'Aisha Bello (@aishabello)')
        self.assertEqual(post.lga, self.lga)
        self.assertTrue(post.card_image)
        from PIL import Image
        with post.card_image.open('rb') as handle:
            image = Image.open(handle)
            image.load()
            self.assertEqual(image.size, (1080, 1350))
        self.assertFalse(CommunityReport.objects.exists())

    def test_anonymous_attribution_fallback(self):
        draft = voice_draft(anonymous=True)
        del draft['author']
        item = review_item('VOICE', draft, 'ma-voice-2',
                           source_url='https://facebook.com/example/posts/3')
        act(self.director, item.pk, 'handoff', item.version, confirmed=True)
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self.assertEqual(post.attribution, 'A Kebbi resident')

    def test_anonymous_label_wins_when_given(self):
        draft = voice_draft(anonymous=True, anonymous_label='A trader in Argungu')
        del draft['author']
        item = review_item('VOICE', draft, 'ma-voice-3',
                           source_url='https://facebook.com/example/posts/4')
        act(self.director, item.pk, 'handoff', item.version, confirmed=True)
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self.assertEqual(post.attribution, 'A trader in Argungu')

    def test_context_wins_over_why_it_matters(self):
        draft = voice_draft(context='Posted during the market reopening week.')
        item = review_item('VOICE', draft, 'ma-voice-4',
                           source_url='https://facebook.com/example/posts/5')
        act(self.director, item.pk, 'handoff', item.version, confirmed=True)
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self.assertEqual(post.context, 'Posted during the market reopening week.')

    def test_duplicate_by_source_url(self):
        item = review_item('VOICE', voice_draft(), 'ma-voice-5',
                           source_url='https://facebook.com/example/posts/6')
        act(self.director, item.pk, 'handoff', item.version, confirmed=True)
        level, _match = duplicate_conflict(
            'VOICE', 'A completely different title for this check',
            source_url='https://facebook.com/example/posts/6',
            body='Some other words entirely.')
        self.assertEqual(level, 'exact')

    def test_duplicate_by_quote_text(self):
        item = review_item('VOICE', voice_draft(), 'ma-voice-6',
                           source_url='https://facebook.com/example/posts/7')
        act(self.director, item.pk, 'handoff', item.version, confirmed=True)
        level, _match = duplicate_conflict(
            'VOICE', 'A completely different title for this check',
            source_url='https://facebook.com/example/posts/999',
            body='"We are ready to work. What we need is a chance to prove it."')
        self.assertEqual(level, 'exact')

    def test_voice_with_opportunity_fields_is_mixed_destination(self):
        item = Item.objects.create(
            key='ma-voice-7', kind='VOICE', title='V',
            original={'title': 'V', 'text': 'E',
                      'source_url': 'https://facebook.com/x'})
        draft = voice_draft(application_link='https://example.com/apply')
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(item, draft)
        self.assertEqual(ctx.exception.code, 'mixed_destination')

    def test_voice_without_source_rejected(self):
        item = Item.objects.create(
            key='ma-voice-8', kind='VOICE', title='V',
            original={'title': 'V', 'text': 'E'})
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(item, voice_draft())
        self.assertEqual(ctx.exception.code, 'missing_voice_source')


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class SignalGateTests(TestCase):
    def setUp(self):
        self.director = media_director('ma_signal_director')

    def _post_signal(self, draft, url):
        return self.client.post(reverse('editorial:brain_submit_item'),
                                data=json.dumps({
                                    'kind': 'SIGNAL', 'title': draft['title'],
                                    'source_url': url, 'source_name': 'Example',
                                    'text': 'Evidence text.', 'draft': draft}),
                                content_type='application/json', **AUTH)

    def test_security_signal_auto_publishes(self):
        # Owner decision, 8 Dec 2026: the signal desk gate is removed —
        # a SECURITY_RESILIENCE signal auto-publishes like any other.
        response = self._post_signal(
            signal_draft(signal_category='SECURITY_RESILIENCE'),
            'https://example.com/sig-security')
        self.assertEqual(response.status_code, 201, response.content[:400])
        self.assertTrue(response.json()['published'])
        item = Item.objects.get(pk=response.json()['item_id'])
        self.assertNotEqual(item.state, 'REVIEW')
        self.assertTrue(Campaign.objects.filter(
            story_profile__kind='SIGNAL').exists())

    def test_established_signal_auto_publishes(self):
        # Owner decision, 8 Dec 2026: ESTABLISHED confidence no longer
        # holds a signal in the desk either.
        response = self._post_signal(
            signal_draft(signal_confidence='ESTABLISHED'),
            'https://example.com/sig-established')
        self.assertEqual(response.status_code, 201, response.content[:400])
        self.assertTrue(response.json()['published'])
        item = Item.objects.get(pk=response.json()['item_id'])
        self.assertNotEqual(item.state, 'REVIEW')
        self.assertTrue(Campaign.objects.exists())

    def test_ordinary_signal_auto_publishes(self):
        response = self._post_signal(signal_draft(), 'https://example.com/sig-ordinary')
        self.assertEqual(response.status_code, 201, response.content[:400])
        self.assertTrue(response.json()['published'])
        self.assertTrue(Campaign.objects.filter(
            story_profile__kind='SIGNAL').exists())

    def test_signal_structure_incomplete_rejected(self):
        response = self._post_signal(
            signal_draft(body='Queues are lengthening across the state.'),
            'https://example.com/sig-structure')
        self.assertEqual(response.status_code, 400)
        self.assertIn('signal_structure_incomplete', response.content.decode())

    def test_signal_with_application_link_is_mixed_destination(self):
        item = Item.objects.create(
            key='ma-sig-mixed', kind='SIGNAL', title='S',
            original={'title': 'S', 'text': 'E'})
        draft = signal_draft(application_link='https://example.com/apply')
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(item, draft)
        self.assertEqual(ctx.exception.code, 'mixed_destination')


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class ImpactKindTests(TestCase):
    def setUp(self):
        self.director = media_director('ma_impact_director')

    def _impact_draft(self, **overrides):
        draft = {
            'title': 'The widow who rebuilt the village well',
            'body': 'Her account of the work, in full.',
            'category': 'HUMAN_INTEREST',
            'why_it_matters': 'Clean water returned to the village.',
            'who_is_affected': 'Households in the village.',
            'who_contributed': 'The widow and the youth group.',
            'consent_confirmed': True, 'consent_basis': 'WRITTEN',
        }
        draft.update(overrides)
        return draft

    def test_consent_gate_rejects_without_consent(self):
        item = Item.objects.create(
            key='ma-impact-1', kind='IMPACT', title='I',
            original={'title': 'I', 'text': 'E'})
        draft = self._impact_draft()
        del draft['consent_confirmed']
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(item, draft)
        self.assertEqual(ctx.exception.code, 'impact_consent_required')

    def test_consent_gate_rejects_without_basis(self):
        item = Item.objects.create(
            key='ma-impact-2', kind='IMPACT', title='I',
            original={'title': 'I', 'text': 'E'})
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(item, self._impact_draft(consent_basis=''))
        self.assertEqual(ctx.exception.code, 'impact_consent_required')

    def test_impact_never_auto_publishes(self):
        response = self.client.post(reverse('editorial:brain_submit_item'),
                                    data=json.dumps({
                                        'kind': 'IMPACT',
                                        'title': 'The widow who rebuilt the village well',
                                        'source_url': 'https://example.com/impact-1',
                                        'source_name': 'Example', 'text': 'Evidence.',
                                        'draft': self._impact_draft()}),
                                    content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 201, response.content[:400])
        item = Item.objects.get(pk=response.json()['item_id'])
        self.assertEqual(item.state, 'REVIEW')
        self.assertFalse(Campaign.objects.exists())

    def test_desk_publish_creates_campaign_and_impact_profile(self):
        item = review_item('IMPACT', self._impact_draft(), 'ma-impact-3',
                           source_url='https://example.com/impact-2')
        result = act(self.director, item.pk, 'handoff', item.version, confirmed=True)
        self.assertEqual(result.state, 'APPLIED')  # §31: published = reviewed
        article = Campaign.objects.get(title='The widow who rebuilt the village well')
        self.assertEqual(article.status, 'PUBLISHED')
        profile = StoryProfile.objects.get(article=article)
        self.assertEqual(profile.kind, 'IMPACT')
        self.assertIn('Clean water', profile.why_it_matters)
        self.assertTrue(article.story_id)
        self.assertTrue(article.consent_records.filter(withdrawn=False).exists())
