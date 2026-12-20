"""§52 Neon transfer fixes: brain published list loads light fields only.

Response shape must stay identical; the queries must not select body /
description / draft columns that the response never returns.
"""
from datetime import date

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from campaigns.models import Campaign
from core.models import CommunityVoicePost, Opportunity
from editorial.models import Item
from telegram_integration.models import BotOutbox

TOKEN = 'test-brain-token'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}


@override_settings(KPN_EDITORIAL_ENABLED=True,
                   KPN_EDITORIAL_BRAIN_TOKEN=TOKEN)
class PublishedLightFieldsTests(TestCase):
    def setUp(self):
        author = get_user_model().objects.create_user(
            username='s52_author', password='x')
        Campaign.objects.create(
            author=author, title='Published Story', slug='published-story',
            status='PUBLISHED', content='Long body text ' * 50)
        Campaign.objects.create(
            author=author, title='Draft Story', slug='draft-story',
            status='DRAFT', content='Hidden')
        Opportunity.objects.create(
            title='Open Opp', slug='open-opp', provider='Provider',
            description='Long description', requirements='Reqs',
            benefits='Benefits', status='OPEN',
            application_link='https://example.com/apply',
            deadline=date(2027, 1, 31))
        Opportunity.objects.create(
            title='Closed Opp', slug='closed-opp', provider='Provider',
            description='Desc', status='CLOSED')
        Item.objects.create(
            key='s52-1', kind='NEWS', title='Waiting Story',
            source_url='https://example.com/waiting', state='REVIEW',
            original={'title': 'Waiting Story', 'text': 'Evidence'},
            draft={'title': 'Waiting Story', 'body': 'Draft body'})
        CommunityVoicePost.objects.create(
            title='A Voice', status='PUBLISHED', attribution='A Resident',
            category='HEALTH',
            source_url='https://example.com/voice', body='Voice body')

    def test_published_shape_identical_and_light(self):
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(
                reverse('editorial:brain_published'), **AUTH)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        # §65: rows also carry category + published_at (light fields).
        self.assertEqual(len(data['articles']), 1)
        article = data['articles'][0]
        self.assertEqual(
            {k: article[k] for k in ('title', 'slug', 'url_path', 'category')},
            {'title': 'Published Story', 'slug': 'published-story',
             'url_path': '/campaigns/article/published-story/',
             'category': 'GENERAL'})
        self.assertIn('published_at', article)
        self.assertIn('coverage', data)
        self.assertEqual(
            data['opportunities'],
            [{'title': 'Open Opp', 'slug': 'open-opp',
              'application_link': 'https://example.com/apply',
              'deadline': '2027-01-31'}])
        self.assertEqual(len(data['brain_items']), 1)
        item = data['brain_items'][0]
        self.assertEqual(
            {k: item[k] for k in ('kind', 'title', 'source_url', 'state')},
            {'kind': 'NEWS', 'title': 'Waiting Story',
             'source_url': 'https://example.com/waiting', 'state': 'REVIEW'})
        self.assertIn('item_id', item)
        self.assertEqual(len(data['voices']), 1)
        voice = data['voices'][0]
        self.assertEqual(voice['title'], 'A Voice')
        self.assertTrue(voice['slug'].startswith('voice-post-'))
        self.assertEqual(voice['url_path'], '/civic/community-voice/')
        self.assertEqual(voice['source_url'], 'https://example.com/voice')

        sql = ' '.join(q['sql'] for q in captured.captured_queries)
        for heavy in ('content_json', 'what_happened', 'why_it_matters',
                      'requirements', 'benefits', '"original"', '"draft"'):
            self.assertNotIn(heavy, sql)

    def test_telegram_outbox_shape_identical_and_light(self):
        BotOutbox.objects.create(kind='CUSTOM', text='queued text',
                                 chat_id='123')
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(
                reverse('editorial:brain_telegram_outbox'), **AUTH)
        self.assertEqual(response.status_code, 200)
        rows = response.json()['outbox']
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            set(rows[0]),
            {'id', 'kind', 'state', 'chat_id', 'telegram_message_id',
             'error', 'created_at'})
        sql = ' '.join(q['sql'] for q in captured.captured_queries)
        self.assertNotIn('"text"', sql)
