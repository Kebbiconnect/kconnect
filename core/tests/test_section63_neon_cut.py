"""§63 Neon transfer next cut (owner, 13 Dec 2026).

Pins: the reminder tick and the publish fan-out no longer read every
verified member when nothing can be sent; the sitemap reads slugs
only; approver selection returns the same set from SQL; anonymous
public pages and public API lists are served from the short-TTL
cache on repeat calls (identical body, ETag/304), while signed-in
page requests bypass it.
"""
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from campaigns.models import Campaign
from core.models import Notification, VoiceTask
from core.notifications import notify_all_members
from core.services.voice_tasks import send_due_reminders
from editorial.tests.helpers import general_member, make_user, media_director
from leadership.models import LGA, Zone
from staff.services.application_notifications import approvers_for


class ReminderTickCutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.director = media_director()
        self.member = general_member('s63_member')

    def test_no_open_task_reads_no_members(self):
        with CaptureQueriesContext(connection) as ctx:
            summary = send_due_reminders()
        self.assertEqual(summary, {'tasks': 0, 'sent': 0})
        # One query: the open-task check. No member load at all.
        self.assertLessEqual(len(ctx), 2)
        self.assertFalse(any('staff_user' in q['sql'] for q in ctx))

    def test_task_not_yet_due_reads_no_members(self):
        VoiceTask.objects.create(
            title='Later', post_url='https://www.facebook.com/kpn/posts/1',
            actions=['SHARE'], created_by=self.director,
            closes_at=timezone.now() + timedelta(days=4))
        with CaptureQueriesContext(connection) as ctx:
            summary = send_due_reminders()
        self.assertEqual(summary['sent'], 0)
        self.assertFalse(any('staff_user' in q['sql'] for q in ctx))

    def test_due_reminder_still_sent_once(self):
        task = VoiceTask.objects.create(
            title='Due', post_url='https://www.facebook.com/kpn/posts/1',
            actions=['SHARE'], created_by=self.director,
            closes_at=timezone.now() + timedelta(hours=12))
        # Age the task so both stages are due.
        VoiceTask.objects.filter(pk=task.pk).update(
            created_at=timezone.now() - timedelta(days=3))
        summary = send_due_reminders()
        self.assertGreaterEqual(summary['sent'], 1)
        self.assertTrue(Notification.objects.filter(
            user=self.member, event='TASK_REMINDER').exists())
        again = send_due_reminders()
        self.assertEqual(again['sent'], 0)


class PublishFanOutCutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.member = general_member('s63_fanout')

    def test_disallowed_event_reads_no_members(self):
        with CaptureQueriesContext(connection) as ctx:
            result = notify_all_members(
                'NEW_ARTICLE', 'New story', 'Body', link='/newsroom/')
        self.assertEqual(result, [])
        self.assertEqual(len(ctx), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_allowed_event_still_notifies(self):
        result = notify_all_members(
            'TASK_AVAILABLE', 'New task', 'Body', link='/account/voice-tasks/')
        self.assertTrue(result)
        self.assertTrue(Notification.objects.filter(
            user=self.member, event='TASK_AVAILABLE').exists())


class SitemapCutTests(TestCase):
    def setUp(self):
        cache.clear()
        Campaign.objects.create(
            title='S63 Story', slug='s63-story', status='PUBLISHED',
            author=media_director('s63_author1'),
            content='x' * 5000, published_at=timezone.now())

    def test_sitemap_lists_slug_without_reading_bodies(self):
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b's63-story', response.content)
        campaign_queries = [q['sql'] for q in ctx
                            if 'campaigns_campaign' in q['sql']]
        self.assertTrue(campaign_queries)
        for sql in campaign_queries:
            self.assertNotIn('"content"', sql)
            self.assertNotIn('content_json', sql)


class ApproversCutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.president = make_user('s63_president', title='President')
        self.zonal = make_user('s63_zonal', title='Senatorial Director',
                               tier='ZONAL', role='ZONAL')
        self.lga_lead = make_user('s63_lga', title='LGA Network Lead',
                                  tier='LGA', role='LGA')
        self.ward_lead = make_user('s63_ward', title='Ward Leader',
                                   tier='WARD', role='WARD')
        self.member = general_member('s63_plain')
        # A leader in a different LGA/zone must not be notified.
        other_zone = Zone.objects.create(name='S63 Other Zone')
        other_lga = LGA.objects.create(name='S63 Other LGA', zone=other_zone)
        self.outsider = make_user('s63_outsider', title='LGA Network Lead',
                                  tier='LGA', role='LGA', status='PENDING')
        self.outsider.zone = other_zone
        self.outsider.lga = other_lga
        self.outsider.ward = None
        self.outsider.status = 'VERIFIED'
        self.outsider.save(update_fields=['zone', 'lga', 'ward', 'status'])
        self.applicant = make_user('s63_applicant', title='LGA Network Lead',
                                   tier='LGA', role='LGA', status='PENDING')

    def test_same_approver_set_from_sql(self):
        names = {u.username for u in approvers_for(self.applicant)}
        self.assertEqual(names, {'s63_president', 's63_zonal', 's63_lga'})


class PublicCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        Campaign.objects.create(
            title='S63 Cached Story', slug='s63-cached-story',
            author=media_director('s63_author2'),
            status='PUBLISHED', content='Body text',
            published_at=timezone.now())

    def test_home_repeat_call_is_cache_hit_with_no_queries(self):
        first = self.client.get('/')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get('X-KPN-Cache'), 'miss')
        with CaptureQueriesContext(connection) as ctx:
            second = self.client.get('/')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')
        self.assertEqual(second.content, first.content)
        self.assertEqual(len(ctx), 0)

    def test_home_conditional_request_returns_304(self):
        first = self.client.get('/')
        etag = first.get('ETag')
        self.assertTrue(etag)
        second = self.client.get('/', HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(second.status_code, 304)

    def test_signed_in_home_bypasses_cache(self):
        self.client.get('/')
        user = general_member('s63_signedin')
        self.client.force_login(user)
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.get('X-KPN-Cache'), 'hit')

    def test_api_newsroom_repeat_call_identical_and_cached(self):
        first = self.client.get('/api/v1/newsroom/')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get('X-KPN-Cache'), 'miss')
        with CaptureQueriesContext(connection) as ctx:
            second = self.client.get('/api/v1/newsroom/')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')
        self.assertEqual(second.content, first.content)
        self.assertEqual(len(ctx), 0)
        self.assertIn(b's63-cached-story', second.content)

    def test_new_story_appears_immediately(self):
        # Invalidation on write: no TTL wait for a published story.
        self.client.get('/api/v1/newsroom/')
        Campaign.objects.create(
            title='S63 Fresh Story', slug='s63-fresh-story',
            status='PUBLISHED', content='Fresh',
            author=general_member('s63_author3'),
            published_at=timezone.now())
        response = self.client.get('/api/v1/newsroom/')
        self.assertIn(b's63-fresh-story', response.content)

    def test_api_impact_cached(self):
        first = self.client.get('/api/v1/impact/')
        self.assertEqual(first.status_code, 200)
        second = self.client.get('/api/v1/impact/')
        self.assertEqual(second.get('X-KPN-Cache'), 'hit')
        self.assertEqual(second.content, first.content)
