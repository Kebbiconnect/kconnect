"""v2.4: category/deadline validation, auto-publish, publish-item rescue,
featured images, and editor powers over published articles."""
import base64
import io
import json
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from campaigns.models import Campaign
from core.models import Opportunity
from editorial import brain, publish
from editorial.brain import BrainError
from editorial.models import Item
from editorial.tests.helpers import make_user, media_director

TOKEN = 'test-brain-token-with-at-least-32-characters'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}
FUTURE = '2027-06-30'


def opp_item(**kw):
    defaults = dict(
        key='pub-opp-1', kind='OPPORTUNITY', title='Opp', state='REVIEW',
        source_url='https://example.com/opp',
        original={'title': 'Opp', 'text': 'Details', 'source_url': 'https://example.com/opp',
                  'application_links': [{'url': 'https://example.com/apply', 'label': 'Apply'}]},
        draft={'title': 'Opp', 'body': 'Body', 'provider': 'NGO', 'category': 'JOB',
               'application_link': 'https://example.com/apply', 'deadline': FUTURE})
    defaults.update(kw)
    return Item.objects.create(**defaults)


class CategoryValidationTests(TestCase):
    def _news(self):
        return Item.objects.create(key='val-news', kind='NEWS', title='N',
                                   original={'title': 'N', 'text': 'E'})

    def _opp(self):
        return Item.objects.create(
            key='val-opp', kind='OPPORTUNITY', title='O',
            original={'title': 'O', 'text': 'E', 'source_url': 'https://example.com/o'})

    def test_opportunity_general_category_rejected(self):
        # The exact bug from production: 'GENERAL' is a news category only.
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(self._opp(), {'title': 'O', 'body': 'B', 'provider': 'P',
                                               'category': 'GENERAL'})
        self.assertEqual(ctx.exception.code, 'invalid_category')

    def test_opportunity_category_alias_normalised(self):
        draft = {'title': 'O', 'body': 'B', 'provider': 'P',
                 'category': 'Scholarships & Education', 'deadline': FUTURE}
        brain.validate_draft(self._opp(), draft)
        self.assertEqual(draft['category'], 'SCHOLARSHIP')

    def test_news_category_alias_normalised(self):
        draft = {'title': 'N', 'body': 'B', 'category': 'Government'}
        brain.validate_draft(self._news(), draft)
        self.assertEqual(draft['category'], 'GOVERNANCE')

    def test_freetext_deadline_rejected(self):
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(self._opp(), {'title': 'O', 'body': 'B', 'provider': 'P',
                                               'category': 'SCHOLARSHIP',
                                               'deadline': '30 November 2026'})
        self.assertEqual(ctx.exception.code, 'invalid_deadline')

    def test_past_deadline_rejected(self):
        with self.assertRaises(BrainError) as ctx:
            brain.validate_draft(self._opp(), {'title': 'O', 'body': 'B', 'provider': 'P',
                                               'category': 'SCHOLARSHIP',
                                               'deadline': '2020-01-01'})
        self.assertEqual(ctx.exception.code, 'deadline_passed')


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class AutoPublishApiTests(TestCase):
    def setUp(self):
        self.director = media_director('pub_director')

    def _post_candidate(self, payload):
        return self.client.post(reverse('editorial:brain_submit_item'),
                                data=json.dumps(payload), content_type='application/json', **AUTH)

    def test_news_candidate_publishes_immediately(self):
        response = self._post_candidate({
            'kind': 'NEWS', 'title': 'Kebbi cyclists celebrate',
            'source_url': 'https://example.com/kebbi-cyclists',
            'source_name': 'Example News', 'text': 'Cyclists in Kebbi celebrated.',
            'draft': {'title': 'Kebbi cyclists celebrate', 'body': 'Cyclists in Kebbi celebrated.',
                      'category': 'YOUTH'}})
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertTrue(body['published'])
        self.assertEqual(body['state'], 'APPLIED')  # §31: published = reviewed
        article = Campaign.objects.get(slug=body['slug'])
        self.assertEqual(article.status, 'PUBLISHED')
        self.assertIsNotNone(article.published_at)
        self.assertEqual(article.author, self.director)
        self.assertEqual(article.reporter_credit, 'KPN_EDITORIAL')

    def test_opportunity_candidate_publishes_open_with_alias_category(self):
        response = self._post_candidate({
            'kind': 'OPPORTUNITY', 'title': 'Big Scholarship 2027',
            'source_url': 'https://example.com/apply-here',
            'source_name': 'Example', 'text': 'Scholarships for Nigerian students.',
            'draft': {'title': 'Big Scholarship 2027', 'body': 'Apply now.',
                      'provider': 'Example Trust', 'category': 'Scholarships & Education',
                      'application_link': 'https://example.com/apply-here',
                      'deadline': FUTURE}})
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertTrue(body['published'])
        opp = Opportunity.objects.get(slug=body['slug'])
        self.assertEqual(opp.status, 'OPEN')
        self.assertEqual(opp.category, 'SCHOLARSHIP')
        self.assertEqual(str(opp.deadline), FUTURE)

    @override_settings(MEDIA_ROOT='/tmp/kpn-test-media')
    def test_news_candidate_with_base64_image_gets_featured_image(self):
        from PIL import Image
        buffer = io.BytesIO()
        Image.new('RGB', (64, 64), 'green').save(buffer, format='PNG')
        payload = {
            'kind': 'NEWS', 'title': 'Kebbi market reopens',
            'source_url': 'https://example.com/kebbi-market',
            'source_name': 'Example News', 'text': 'A market in Kebbi reopened.',
            'draft': {'title': 'Kebbi market reopens', 'body': 'A market in Kebbi reopened.',
                      'category': 'MARKETS',
                      'image_base64': base64.b64encode(buffer.getvalue()).decode()}}
        response = self._post_candidate(payload)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['published'])
        self.assertEqual(response.json()['image_warning'], '')
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertTrue(article.featured_image)

    def test_broken_image_url_holds_story_for_retry(self):
        # §49 (owner rule 7 Dec 2026, crash report 10 Dec 2026): this
        # test previously pinned the old publish-imageless-with-warning
        # behaviour. News must carry a real image, so a supplied image
        # that cannot be attached now holds the story in REVIEW with a
        # stable code instead of publishing it imageless.
        payload = {
            'kind': 'NEWS', 'title': 'Kebbi school wins prize',
            'source_url': 'https://example.com/kebbi-school',
            'source_name': 'Example News', 'text': 'A school in Kebbi won a prize.',
            'draft': {'title': 'Kebbi school wins prize', 'body': 'A school in Kebbi won a prize.',
                      'category': 'EDUCATION',
                      'image_url': 'https://example.com/missing.png'}}
        with mock.patch.object(publish.requests, 'get', side_effect=RuntimeError('boom')):
            response = self._post_candidate(payload)
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()['published'])
        self.assertEqual(response.json()['publish_error'], 'image_download_failed')
        self.assertEqual(response.json()['state'], 'REVIEW')
        self.assertFalse(Campaign.objects.exists())


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class PublishItemRescueTests(TestCase):
    def test_publish_item_repairs_stuck_opportunity(self):
        # A legacy stuck item: stored draft has the old broken values.
        item = opp_item(draft={'title': 'NNPC Scholarship', 'body': 'Body',
                               'provider': 'NNPC/SNEPCo', 'category': 'GENERAL',
                               'application_link': 'https://example.com/apply',
                               'deadline': '30 November 2026'})
        # Without corrections it still fails validation.
        response = self.client.post(reverse('editorial:brain_publish_item'),
                                    data=json.dumps({'item_id': item.pk}),
                                    content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 400)
        # With corrections it publishes.
        response = self.client.post(
            reverse('editorial:brain_publish_item'),
            data=json.dumps({'item_id': item.pk,
                             'draft_overrides': {'category': 'SCHOLARSHIP', 'deadline': FUTURE}}),
            content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['published'])
        item.refresh_from_db()
        self.assertEqual(item.state, 'APPLIED')  # §31: published = reviewed
        self.assertEqual(Opportunity.objects.get(slug=response.json()['slug']).category, 'SCHOLARSHIP')

    def test_synthetic_item_can_never_publish(self):
        item = Item.objects.create(key='pub-syn', kind='NEWS', title='T', state='REVIEW',
                                   original={'title': 'T', 'text': 'E', 'synthetic': True},
                                   draft={'title': 'T', 'body': 'B', 'category': 'GENERAL'})
        with self.assertRaises(BrainError) as ctx:
            publish.publish_brain_item(item)
        self.assertEqual(ctx.exception.code, 'synthetic_not_publishable')


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=False)
class PublishItemGateTests(TestCase):
    def test_publish_item_refuses_when_auto_publish_off(self):
        item = opp_item()
        response = self.client.post(reverse('editorial:brain_publish_item'),
                                    data=json.dumps({'item_id': item.pk}),
                                    content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Opportunity.objects.exists())


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class SourceButtonTests(TestCase):
    """v2.4.4 (owner request): the source of a brain-published story
    must be a clickable link button on the article page, stored in
    dedicated fields — not a dead plain-text line inside the article."""

    def setUp(self):
        self.director = media_director('src_director')

    def test_published_news_stores_source_fields_and_page_shows_button(self):
        response = self.client.post(
            reverse('editorial:brain_submit_item'),
            data=json.dumps({
                'kind': 'NEWS', 'title': 'Kebbi farmers receive inputs',
                'source_url': 'https://example.com/kebbi-farmers',
                'source_name': 'Example News', 'text': 'Farmers in Kebbi received inputs.',
                'draft': {'title': 'Kebbi farmers receive inputs',
                          'body': 'Farmers in Kebbi received inputs today.',
                          'category': 'AGRICULTURE'}}),
            content_type='application/json', **AUTH)
        self.assertEqual(response.status_code, 201)
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertEqual(article.source_url, 'https://example.com/kebbi-farmers')
        self.assertEqual(article.source_name, 'Example News')
        block_texts = [b['data'].get('text', '') for b in article.content_json['blocks']]
        self.assertFalse(any(t.startswith('Source:') for t in block_texts), block_texts)
        page = self.client.get(f'/campaigns/article/{article.slug}/')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'href="https://example.com/kebbi-farmers"')
        self.assertContains(page, 'Source: Example News')

    def test_backfill_extracts_trailing_text_source(self):
        from campaigns.source_backfill import extract_text_source
        article = Campaign.objects.create(
            author=self.director, title='Old story', slug='old-story-src',
            status='PUBLISHED', reporter_credit='KPN_EDITORIAL',
            content='Body text\n\nSource: https://punchng.com/story',
            content_json={'blocks': [
                {'type': 'paragraph', 'data': {'text': 'Body text'}},
                {'type': 'paragraph', 'data': {'text': 'Source: https://punchng.com/story'}}]})
        url, changed = extract_text_source(article)
        self.assertTrue(changed)
        self.assertEqual(url, 'https://punchng.com/story')
        self.assertEqual(len(article.content_json['blocks']), 1)
        self.assertNotIn('Source:', article.content)


class EditPublishedFlowTests(TestCase):
    """Owner report 2026-10-30: editing a published article must be
    save-only — the edit page must not offer 'Submit for Review', and
    following that URL for a live article must not scold the editor."""

    def setUp(self):
        self.director = media_director()
        self.article = Campaign.objects.create(
            author=self.director, title='Live Story', slug='live-story-flow',
            status='PUBLISHED', content='Body text',
            published_at=timezone.now(), reporter_credit='KPN_EDITORIAL')

    def test_edit_page_has_no_submit_for_review_for_published(self):
        self.client.force_login(self.director)
        response = self.client.get(f'/campaigns/edit/{self.article.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Submit for Review')
        self.assertContains(response, 'Save Changes')

    def test_submit_url_for_published_redirects_without_error(self):
        self.client.force_login(self.director)
        response = self.client.get(
            f'/campaigns/submit-review/{self.article.pk}/', follow=True)
        self.assertEqual(response.status_code, 200)
        self.article.refresh_from_db()
        self.assertEqual(self.article.status, 'PUBLISHED')
        messages = [str(m) for m in response.context['messages']]
        self.assertTrue(any('already published' in m for m in messages), messages)

    def test_returned_article_can_be_resubmitted(self):
        self.article.status = 'REJECTED'
        self.article.save(update_fields=['status'])
        self.client.force_login(self.director)
        response = self.client.post(f'/campaigns/submit-review/{self.article.pk}/')
        self.assertEqual(response.status_code, 302)
        self.article.refresh_from_db()
        self.assertEqual(self.article.status, 'PENDING')

    def test_my_articles_is_a_primary_quick_action_for_media_director(self):
        from staff.quick_actions import actions_for
        actions = actions_for(self.director)
        keys = [a['key'] for a in actions]
        self.assertIn('my_articles', keys)
        self.assertLess(keys.index('my_articles'), 4)
        mine = [a for a in actions if a['key'] == 'my_articles'][0]
        self.assertEqual(mine['url'], '/campaigns/my-articles/')


class DuplicateGuardTests(TestCase):
    def test_conflict_exact_title_different_case_and_punctuation(self):
        Campaign.objects.create(author=media_director('dup_director'), title='Kebbi Youth Wins Big!',
                                slug='dup-1', status='PUBLISHED')
        level, _ = publish.duplicate_conflict('NEWS', 'kebbi youth wins big')
        self.assertEqual(level, 'exact')

    def test_conflict_none_for_unrelated_title(self):
        Campaign.objects.create(author=media_director('dup_director2'), title='Argungu Fishing Festival Dates',
                                slug='dup-2', status='PUBLISHED')
        level, _ = publish.duplicate_conflict('NEWS', 'Zuru Emirate Announces New Palace Museum')
        self.assertEqual(level, '')

    def test_publish_exact_duplicate_dismisses_item_without_second_copy(self):
        director = media_director('dup_director3')
        Campaign.objects.create(author=director, title='Kebbi cyclists celebrate',
                                slug='dup-3', status='PUBLISHED')
        item = Item.objects.create(
            key='dup-item-1', kind='NEWS', title='Kebbi cyclists celebrate', state='REVIEW',
            original={'title': 'Kebbi cyclists celebrate', 'text': 'E'},
            draft={'title': 'Kebbi cyclists celebrate', 'body': 'Body', 'category': 'YOUTH'})
        result = publish.publish_brain_item(item)
        self.assertFalse(result['published'])
        self.assertTrue(result['duplicate'])
        item.refresh_from_db()
        self.assertEqual(item.state, 'DISMISSED')
        self.assertEqual(Campaign.objects.filter(title='Kebbi cyclists celebrate').count(), 1)


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class DuplicateCandidateApiTests(TestCase):
    def setUp(self):
        media_director('dup_api_director')

    def _post(self, payload):
        return self.client.post(reverse('editorial:brain_submit_item'),
                                data=json.dumps(payload), content_type='application/json', **AUTH)

    def _news_payload(self, url):
        return {'kind': 'NEWS', 'title': 'Kebbi cyclists celebrate a big win',
                'source_url': url, 'source_name': 'Example', 'text': 'Cyclists in Kebbi celebrated.',
                'draft': {'title': 'Kebbi cyclists celebrate a big win',
                          'body': 'Cyclists in Kebbi celebrated.', 'category': 'YOUTH'}}

    def test_same_story_from_another_source_rejected(self):
        first = self._post(self._news_payload('https://example.com/first-report'))
        self.assertEqual(first.status_code, 201)
        self.assertTrue(first.json()['published'])
        second = self._post(self._news_payload('https://other.example.net/second-report'))
        self.assertEqual(second.status_code, 400)
        self.assertEqual(second.json()['code'], 'duplicate_candidate')
        self.assertEqual(Campaign.objects.count(), 1)

    def test_opportunity_with_same_application_link_rejected(self):
        Opportunity.objects.create(
            title='Existing Scholarship', slug='existing-scholarship', category='SCHOLARSHIP',
            provider='Trust', description='d', application_link='https://example.com/apply-portal',
            status='OPEN')
        payload = {'kind': 'OPPORTUNITY', 'title': 'A Different Listing Of The Same Scholarship',
                   'source_url': 'https://example.com/apply-portal',
                   'source_name': 'Example', 'text': 'Scholarship listing.',
                   'draft': {'title': 'A Different Listing Of The Same Scholarship', 'body': 'Apply.',
                             'provider': 'Trust', 'category': 'SCHOLARSHIP',
                             'application_link': 'https://example.com/apply-portal',
                             'deadline': FUTURE}}
        response = self._post(payload)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'duplicate_candidate')
        self.assertEqual(Opportunity.objects.count(), 1)

    def test_published_endpoint_lists_live_content(self):
        self._post(self._news_payload('https://example.com/listed-report'))
        response = self.client.get(reverse('editorial:brain_published'), **AUTH)
        self.assertEqual(response.status_code, 200)
        titles = [row['title'] for row in response.json()['articles']]
        self.assertIn('Kebbi cyclists celebrate a big win', titles)
        response = self.client.get(reverse('editorial:brain_published'))
        self.assertEqual(response.status_code, 401)


class EditorArticlePowersTests(TestCase):
    def setUp(self):
        self.director = media_director('pw_director')
        self.writer = make_user('pw_writer', title='Ward Coordinator', role='WARD',
                                first_name='Writer', last_name='Person')
        self.article = Campaign.objects.create(
            author=self.writer, title='Live story', slug='live-story',
            status='PUBLISHED', content='Body text', reporter_credit='KPN_EDITORIAL')

    def test_director_can_edit_published_article_and_it_stays_published(self):
        self.client.force_login(self.director)
        response = self.client.get(reverse('campaigns:edit_article', args=[self.article.pk]))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse('campaigns:edit_article', args=[self.article.pk]), {
            'title': 'Live story corrected', 'subheadline': '', 'category': 'GENERAL',
            'verification_status': 'DEVELOPING', 'reporter_credit': 'KPN_EDITORIAL',
            'location': '', 'meta_description': '', 'content_json': ''})
        self.assertEqual(response.status_code, 302)
        self.article.refresh_from_db()
        self.assertEqual(self.article.title, 'Live story corrected')
        self.assertEqual(self.article.status, 'PUBLISHED')

    def test_writer_cannot_edit_published_article(self):
        self.client.force_login(self.writer)
        response = self.client.get(reverse('campaigns:edit_article', args=[self.article.pk]))
        self.assertEqual(response.status_code, 302)
        self.article.refresh_from_db()
        self.assertEqual(self.article.title, 'Live story')

    def test_director_cannot_delete_published_article_but_can_archive_it(self):
        # Behaviour changed in v2.5.0 (KPN Media Phase 1, owner spec
        # 2026-11-01): published articles are part of the permanent
        # story archive and can no longer be hard-deleted — this
        # supersedes the 2026-10-30 delete-anything rule for published
        # records. The director archives instead; the record survives.
        self.client.force_login(self.director)
        response = self.client.post(reverse('campaigns:delete_article', args=[self.article.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Campaign.objects.filter(pk=self.article.pk).exists())
        response = self.client.post(reverse('campaigns:archive_article', args=[self.article.pk]))
        self.assertEqual(response.status_code, 302)
        self.article.refresh_from_db()
        self.assertEqual(self.article.status, 'ARCHIVED')

    def test_writer_cannot_delete_published_article(self):
        own = Campaign.objects.create(author=self.writer, title='Mine', slug='mine-live',
                                      status='PUBLISHED', content='x')
        self.client.force_login(self.writer)
        self.client.post(reverse('campaigns:delete_article', args=[own.pk]))
        self.assertTrue(Campaign.objects.filter(pk=own.pk).exists())

    def test_public_article_page_shows_editorial_team_not_author(self):
        response = self.client.get(reverse('campaigns:article_detail', args=[self.article.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'KPN Editorial Team')
        self.assertNotContains(response, self.writer.get_full_name())
