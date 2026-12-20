"""§65 recent-only cut (owner, 20 Dec 2026): brain published list reads
only recent articles/voices (72h default) and open unexpired
opportunities; kind/since parameters narrow further; coverage stated.
"""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from campaigns.models import Campaign
from core.models import CommunityVoicePost, Opportunity
from editorial.models import Item
from telegram_integration.models import BotOutbox

TOKEN = 's65-test-token'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}


@override_settings(KPN_EDITORIAL_ENABLED=True,
                   KPN_EDITORIAL_BRAIN_TOKEN=TOKEN)
class RecentOnlyPublishedTests(TestCase):
    def setUp(self):
        self.author = get_user_model().objects.create_user(
            username='s65_author', password='pw')
        now = timezone.now()
        self.recent = self._article('Recent Story', 'recent-story',
                                    now - timedelta(hours=5))
        self.yesterday = self._article('Yesterday Story', 'yesterday-story',
                                       now - timedelta(hours=30))
        self.old = self._article('Old Story', 'old-story',
                                 now - timedelta(days=10))
        self.sports = self._article('Sports Story', 'sports-story',
                                    now - timedelta(hours=2),
                                    category='SPORTS')
        today = timezone.localdate()
        self.opp_today = self._opp('Deadline Today', 'deadline-today',
                                   today)
        self.opp_future = self._opp('Future Opp', 'future-opp',
                                    today + timedelta(days=30))
        self.opp_expired = self._opp('Expired Opp', 'expired-opp',
                                     today - timedelta(days=1))
        self.opp_no_deadline = self._opp('No Deadline Opp', 'no-deadline',
                                         None)
        self.opp_closed = self._opp('Closed Opp', 'closed-opp',
                                    today + timedelta(days=10),
                                    status='CLOSED')
        Item.objects.create(key='s65-news', kind='NEWS', title='Tracked News',
                            state='REVIEW', original={})
        Item.objects.create(key='s65-opp', kind='OPPORTUNITY',
                            title='Tracked Opp', state='REVIEW', original={})
        voice = CommunityVoicePost.objects.create(
            title='Recent Voice', status='PUBLISHED',
            attribution='A Resident', category='HEALTH',
            source_url='https://example.com/voice', body='Body')
        CommunityVoicePost.objects.filter(pk=voice.pk).update(
            published_at=now - timedelta(hours=3))
        old_voice = CommunityVoicePost.objects.create(
            title='Old Voice', status='PUBLISHED',
            attribution='A Resident', category='HEALTH',
            source_url='https://example.com/old-voice', body='Body')
        CommunityVoicePost.objects.filter(pk=old_voice.pk).update(
            published_at=now - timedelta(days=9),
            created_at=now - timedelta(days=9))

    def _article(self, title, slug, published_at, category='GENERAL'):
        article = Campaign.objects.create(
            author=self.author, title=title, slug=slug, status='PUBLISHED',
            category=category, content='Body')
        Campaign.objects.filter(pk=article.pk).update(
            published_at=published_at, created_at=published_at)
        return article

    def _opp(self, title, slug, deadline, status='OPEN'):
        return Opportunity.objects.create(
            title=title, slug=slug, provider='Provider',
            description='Desc', status=status,
            application_link=f'https://example.com/{slug}',
            deadline=deadline)

    def get(self, **params):
        response = self.client.get(reverse('editorial:brain_published'),
                                   params, **AUTH)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_default_window_recent_only(self):
        data = self.get()
        slugs = {a['slug'] for a in data['articles']}
        self.assertEqual(slugs, {'recent-story', 'yesterday-story',
                                 'sports-story'})
        self.assertNotIn('old-story', slugs)  # out of scope by design
        self.assertEqual([v['title'] for v in data['voices']],
                         ['Recent Voice'])
        self.assertEqual(data['coverage']['window_hours'], 72)
        self.assertEqual(data['coverage']['kind'], 'ALL')
        self.assertFalse(data['coverage']['truncated']['articles'])

    def test_opportunity_deadline_boundaries(self):
        data = self.get(kind='OPPORTUNITY')
        slugs = {o['slug'] for o in data['opportunities']}
        # Deadline today stays open all day; yesterday expired is out;
        # closed is out; no-deadline cannot be proven expired, stays.
        self.assertEqual(slugs, {'deadline-today', 'future-opp',
                                 'no-deadline'})
        self.assertEqual(data['articles'], [])
        self.assertEqual(data['voices'], [])
        self.assertEqual([i['kind'] for i in data['brain_items']],
                         ['OPPORTUNITY'])

    def test_kind_sports_only_sports_articles(self):
        data = self.get(kind='SPORTS')
        self.assertEqual([a['slug'] for a in data['articles']],
                         ['sports-story'])
        self.assertEqual(data['opportunities'], [])

    def test_kind_voice_only_voices(self):
        data = self.get(kind='VOICE')
        self.assertEqual(data['articles'], [])
        self.assertEqual(len(data['voices']), 1)

    def test_since_hours_widens_and_narrows(self):
        wide = self.get(since_hours=24 * 14)
        self.assertIn('old-story', {a['slug'] for a in wide['articles']})
        narrow = self.get(since_hours=1)
        self.assertEqual(narrow['articles'], [])

    def test_since_iso_date(self):
        since = (timezone.localdate() - timedelta(days=11)).isoformat()
        data = self.get(since=since)
        self.assertIn('old-story', {a['slug'] for a in data['articles']})

    def test_unknown_kind_rejected(self):
        response = self.client.get(reverse('editorial:brain_published'),
                                   {'kind': 'WEATHER'}, **AUTH)
        self.assertEqual(response.status_code, 400)

    def test_recent_duplicate_still_caught_open_opp_still_caught(self):
        # Dedupe correctness: a duplicate of yesterday's story and of an
        # open opportunity are both inside coverage.
        data = self.get()
        self.assertIn('Yesterday Story',
                      {a['title'] for a in data['articles']})
        self.assertIn('Future Opp',
                      {o['title'] for o in data['opportunities']})

    def test_telegram_outbox_recent_plus_queued(self):
        now = timezone.now()
        old_sent = BotOutbox.objects.create(kind='CUSTOM', text='old',
                                            chat_id='1', state='SENT')
        BotOutbox.objects.filter(pk=old_sent.pk).update(
            created_at=now - timedelta(days=30))
        old_queued = BotOutbox.objects.create(kind='CUSTOM', text='stuck',
                                              chat_id='1', state='QUEUED')
        BotOutbox.objects.filter(pk=old_queued.pk).update(
            created_at=now - timedelta(days=30))
        BotOutbox.objects.create(kind='CUSTOM', text='new', chat_id='1',
                                 state='SENT')
        response = self.client.get(
            reverse('editorial:brain_telegram_outbox'), **AUTH)
        self.assertEqual(response.status_code, 200)
        ids = [r['id'] for r in response.json()['outbox']]
        self.assertNotIn(old_sent.pk, ids)
        self.assertIn(old_queued.pk, ids)  # stuck row never hidden
        self.assertEqual(ids[0], max(ids))  # newest first
