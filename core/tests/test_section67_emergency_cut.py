"""§67 emergency traffic cut (23 Dec 2026).

Pins: emergency TTL stretch and its env-flag off position; tracking
parameters and www/apex host no longer bust the public cache; HEAD
is cached; the article page is cached for anonymous readers while
its view count still increments (tiny UPDATE on hit) and signed-in
readers bypass; the remaining public pages/API are cached; search
caches anonymous only; the notification badge caches per user in
emergency mode only; the health check remembers success briefly in
emergency mode; a user save does not wipe the cache in emergency
mode but publishing still does.
"""
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from campaigns.models import Campaign
from core import health
from core.public_cache import effective_ttl
from editorial.tests.helpers import general_member, media_director


@override_settings(KPN_EMERGENCY_TRAFFIC_CUT=True)
class EmergencyTTLTests(TestCase):
    def test_ttls_stretch_in_emergency(self):
        self.assertEqual(effective_ttl(120), 3600)
        self.assertEqual(effective_ttl(300), 21600)

    @override_settings(KPN_EMERGENCY_TRAFFIC_CUT=False)
    def test_ttls_unchanged_when_off(self):
        self.assertEqual(effective_ttl(120), 120)
        self.assertEqual(effective_ttl(300), 300)


@override_settings(KPN_EMERGENCY_TRAFFIC_CUT=True)
class EmergencyCacheKeyTests(TestCase):
    def setUp(self):
        cache.clear()
        Campaign.objects.create(
            title='S67 Story', slug='s67-story', status='PUBLISHED',
            author=media_director('s67_author'), content='Body',
            published_at=timezone.now())

    def test_tracking_params_do_not_bust_cache(self):
        first = self.client.get('/?utm_source=facebook&fbclid=abc123')
        self.assertEqual(first.get('X-KPN-Cache'), 'miss')
        self.assertIn('max-age=3600', first.get('Cache-Control'))
        with CaptureQueriesContext(connection) as ctx:
            second = self.client.get('/?utm_campaign=x&gclid=zzz')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')
        self.assertEqual(len(ctx), 0)

    def test_www_and_apex_share_cache(self):
        self.client.get('/', HTTP_HOST='www.kpn.com.ng')
        second = self.client.get('/', HTTP_HOST='kpn.com.ng')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')

    def test_real_params_still_separate(self):
        self.client.get('/opportunities/?category=SCHOLARSHIP')
        other = self.client.get('/opportunities/?category=JOB')
        self.assertEqual(other.get('X-KPN-Cache'), 'miss')

    def test_head_is_cached(self):
        self.client.get('/')
        head = self.client.head('/')
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head.get('X-KPN-Cache'), 'hit')


@override_settings(KPN_EMERGENCY_TRAFFIC_CUT=True)
class EmergencyArticleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.article = Campaign.objects.create(
            title='S67 Article', slug='s67-article', status='PUBLISHED',
            author=media_director('s67_art_author'), content='Long body',
            published_at=timezone.now(), views=10)

    def test_article_cached_and_views_still_count(self):
        first = self.client.get('/campaigns/article/s67-article/')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get('X-KPN-Cache'), 'miss')
        with CaptureQueriesContext(connection) as ctx:
            second = self.client.get(
                '/campaigns/article/s67-article/?fbclid=share1')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')
        # Exactly one tiny UPDATE on the hit; no article re-read.
        self.assertEqual(len(ctx), 1)
        self.assertIn('UPDATE', ctx[0]['sql'].upper())
        self.article.refresh_from_db()
        self.assertEqual(self.article.views, 12)

    def test_signed_in_article_bypasses_cache(self):
        self.client.get('/campaigns/article/s67-article/')
        self.client.force_login(general_member('s67_reader'))
        response = self.client.get('/campaigns/article/s67-article/')
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.get('X-KPN-Cache'), 'hit')

    def test_unpublished_article_still_404_and_uncached(self):
        Campaign.objects.create(
            title='S67 Draft', slug='s67-draft', status='DRAFT',
            author=general_member('s67_draft_author'), content='x')
        for _ in range(2):
            response = self.client.get('/campaigns/article/s67-draft/')
            self.assertEqual(response.status_code, 404)
            self.assertNotEqual(response.get('X-KPN-Cache'), 'hit')


@override_settings(KPN_EMERGENCY_TRAFFIC_CUT=True)
class EmergencyPublicSurfaceTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_remaining_public_pages_cached(self):
        for path in ('/signals/', '/promises/', '/projects/',
                     '/archive/', '/impact/stories/', '/newsroom/lga/',
                     '/network-rankings/'):
            cache.clear()
            first = self.client.get(path)
            self.assertEqual(first.status_code, 200, path)
            second = self.client.get(path)
            self.assertEqual(second.get('X-KPN-Cache'), 'hit', path)

    def test_remaining_public_api_cached(self):
        for path in ('/api/v1/content/home/', '/api/v1/content/about/',
                     '/api/v1/content/faq/', '/api/v1/gallery/',
                     '/api/v1/', '/api/v1/health/'):
            cache.clear()
            first = self.client.get(path)
            self.assertEqual(first.status_code, 200, path)
            second = self.client.get(path)
            self.assertEqual(second.get('X-KPN-Cache'), 'hit', path)

    def test_search_caches_anonymous_only(self):
        Campaign.objects.create(
            title='S67 Searchable', slug='s67-searchable',
            status='PUBLISHED', author=media_director('s67_search_author'),
            content='Body', published_at=timezone.now())
        first = self.client.get('/api/v1/search/?q=s67')
        self.assertEqual(first.status_code, 200)
        second = self.client.get('/api/v1/search/?q=s67&utm_source=x')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')
        self.assertNotIn(b'"members"', second.content)
        self.client.force_login(general_member('s67_searcher'))
        signed = self.client.get('/api/v1/search/?q=s67')
        self.assertEqual(signed.status_code, 200)
        self.assertNotEqual(signed.get('X-KPN-Cache'), 'hit')

    def test_newsroom_list_is_light_in_emergency(self):
        Campaign.objects.create(
            title='S67 Heavy', slug='s67-heavy', status='PUBLISHED',
            author=general_member('s67_heavy_author'),
            content='word ' * 2000, published_at=timezone.now())
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get('/api/v1/newsroom/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'word word word', response.content)
        self.assertIn(b'"content":""', response.content)
        for query in ctx:
            if 'campaigns_campaign' in query['sql'] and 'SELECT' in query['sql']:
                self.assertNotIn('"content_json"', query['sql'])
        # Detail still carries the full body for the old app.
        detail = self.client.get('/api/v1/newsroom/s67-heavy/')
        self.assertIn(b'word word word', detail.content)

    def test_sitemap_long_ttl_in_emergency(self):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        self.assertIn('max-age=21600', response.get('Cache-Control'))


@override_settings(KPN_EMERGENCY_TRAFFIC_CUT=True)
class EmergencyBadgeAndHealthTests(TestCase):
    def setUp(self):
        cache.clear()
        health._last_ok_at = 0.0

    def test_badge_cached_per_user_in_emergency(self):
        from rest_framework.test import APIClient
        user = general_member('s67_badge')
        self.client = APIClient()
        self.client.force_authenticate(user=user)
        first = self.client.get('/api/v1/notifications/summary/')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get('X-KPN-Cache'), 'miss')
        self.assertIn('private', first.get('Cache-Control'))
        second = self.client.get('/api/v1/notifications/summary/')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')
        self.assertEqual(second.content, first.content)

    @override_settings(KPN_EMERGENCY_TRAFFIC_CUT=False)
    def test_badge_not_cached_when_emergency_off(self):
        from rest_framework.test import APIClient
        user = general_member('s67_badge_off')
        self.client = APIClient()
        self.client.force_authenticate(user=user)
        self.client.get('/api/v1/notifications/summary/')
        second = self.client.get('/api/v1/notifications/summary/')
        self.assertNotEqual(second.get('X-KPN-Cache'), 'hit')

    def test_health_success_remembered_in_emergency(self):
        first = self.client.get('/health/ready/')
        self.assertEqual(first.status_code, 200)
        with CaptureQueriesContext(connection) as ctx:
            second = self.client.get('/health/ready/')
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(ctx), 0)


@override_settings(KPN_EMERGENCY_TRAFFIC_CUT=True)
class EmergencyInvalidationTests(TestCase):
    def setUp(self):
        cache.clear()
        Campaign.objects.create(
            title='S67 Base', slug='s67-base', status='PUBLISHED',
            author=media_director('s67_inv_author'), content='Body',
            published_at=timezone.now())

    def test_user_save_does_not_wipe_cache_in_emergency(self):
        self.client.get('/')
        user = general_member('s67_login_user')
        user.save()  # login last_login-style save
        response = self.client.get('/')
        self.assertEqual(response.get('X-KPN-Cache'), 'hit')

    def test_publishing_still_clears_cache_in_emergency(self):
        self.client.get('/api/v1/newsroom/')
        Campaign.objects.create(
            title='S67 Fresh', slug='s67-fresh', status='PUBLISHED',
            author=general_member('s67_fresh_author'), content='Fresh',
            published_at=timezone.now())
        response = self.client.get('/api/v1/newsroom/')
        self.assertIn(b's67-fresh', response.content)
