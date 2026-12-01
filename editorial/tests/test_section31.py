"""§31 (owner, 1 Dec 2026): publish notifications on every path,
review-queue notifications for pending community reports, and
editorial item states that reflect reality.

Fix 1 — a brain/desk publish fires the all-member notification for
VOICE and desk OPPORTUNITY items too (NEWS already did).
Fix 2 — a community report waiting for review notifies the users who
hold the reviewing capability (Director of Media, President).
Fix 5 — a successful publish lands the item in APPLIED (reviewed &
published); a failed publish leaves it in the review queue; the 0006
backfill moves already-published items out of WAITING/HANDED_OFF.
"""
import importlib

from django.apps import apps
from django.test import TestCase, override_settings
from django.utils import timezone

from campaigns.models import Campaign
from core.models import (CommunityReport, CommunityVoicePost,
                         Notification, Opportunity)
from editorial import publish
from editorial.brain import BrainError
from editorial.models import Item
from editorial.services import act
from editorial.tests.helpers import (general_member, media_director,
                                     president)
from editorial.tests.test_master_agent import review_item, voice_draft

FUTURE = '2027-06-30'


def opp_review_item(key='s31-opp'):
    return Item.objects.create(
        key=key, kind='OPPORTUNITY', title='Desk Opp', state='REVIEW',
        source_url='https://example.com/opp',
        original={'title': 'Desk Opp', 'text': 'Details',
                  'source_url': 'https://example.com/opp',
                  'application_links': [{'url': 'https://example.com/apply',
                                         'label': 'Apply'}]},
        draft={'title': 'Desk Opp', 'body': 'Body', 'provider': 'NGO',
               'category': 'JOB',
               'application_link': 'https://example.com/apply',
               'deadline': FUTURE})


@override_settings(KPN_EDITORIAL_ENABLED=True)
class PublishNotificationTests(TestCase):
    def setUp(self):
        self.director = media_director('s31_director')
        self.member = general_member('s31_member')

    def test_voice_desk_publish_notifies_all_members(self):
        from leadership.models import LGA, Zone
        zone = Zone.objects.create(name='Kebbi Central')
        LGA.objects.create(name='Birnin Kebbi', zone=zone)
        item = review_item('VOICE', voice_draft(), 's31-voice-1',
                           source_url='https://facebook.com/example/posts/31')
        with self.captureOnCommitCallbacks(execute=True):
            result = act(self.director, item.pk, 'handoff', item.version,
                         confirmed=True)
        self.assertEqual(result.state, 'APPLIED')
        note = Notification.objects.get(user=self.member, event='NEW_VOICE')
        self.assertEqual(note.target_type, 'voice')
        post = CommunityVoicePost.objects.get(status='PUBLISHED')
        self.assertEqual(note.target_id, post.pk)

    def test_desk_opportunity_handoff_notifies_all_members(self):
        item = opp_review_item()
        with self.captureOnCommitCallbacks(execute=True):
            result = act(self.director, item.pk, 'handoff', item.version,
                         confirmed=True)
        self.assertEqual(result.state, 'APPLIED')
        self.assertTrue(Opportunity.objects.filter(title='Desk Opp').exists())
        note = Notification.objects.get(user=self.member,
                                        event='NEW_OPPORTUNITY')
        self.assertEqual(note.target_type, 'opportunity')

    def test_brain_news_publish_notifies_and_applies(self):
        item = Item.objects.create(
            key='s31-news', kind='NEWS', title='Brain story', state='REVIEW',
            source_url='https://example.com/story',
            original={'title': 'Brain story', 'text': 'Evidence',
                      'source_url': 'https://example.com/story'},
            draft={'title': 'Brain story', 'body': 'Body text.',
                   'category': 'GENERAL'})
        with self.captureOnCommitCallbacks(execute=True):
            publish.publish_brain_item(item)
        item.refresh_from_db()
        self.assertEqual(item.state, 'APPLIED')
        article = Campaign.objects.get(title='Brain story')
        self.assertEqual(article.status, 'PUBLISHED')
        self.assertTrue(Notification.objects.filter(
            user=self.member, event='NEW_ARTICLE',
            target_id=article.pk).exists())

    def test_failed_publish_stays_in_review_queue(self):
        item = opp_review_item('s31-opp-bad')
        item.draft = {'title': 'Desk Opp', 'body': 'Body', 'provider': 'NGO',
                      'category': 'GENERAL',  # news-only category: invalid
                      'application_link': 'https://example.com/apply',
                      'deadline': FUTURE}
        item.save(update_fields=['draft'])
        with self.assertRaises(BrainError):
            publish.publish_brain_item(item)
        item.refresh_from_db()
        self.assertEqual(item.state, 'REVIEW')
        self.assertFalse(Opportunity.objects.filter(title='Desk Opp').exists())


@override_settings(KPN_EDITORIAL_ENABLED=True)
class CommunityReportReviewNotificationTests(TestCase):
    def setUp(self):
        self.director = media_director('s31_cr_director')
        self.president = president('s31_cr_president')
        self.member = general_member('s31_cr_member')

    def _report(self, status='PENDING'):
        return CommunityReport.objects.create(
            reporter_name='Amina', category='EDUCATION',
            location_details='Birnin Kebbi',
            what_happened='A school needs books', status=status)

    def test_pending_report_notifies_reviewers_only(self):
        with self.captureOnCommitCallbacks(execute=True):
            report = self._report()
        for reviewer in (self.director, self.president):
            self.assertTrue(Notification.objects.filter(
                user=reviewer, event='COMMUNITY_REPORT_SUBMITTED',
                target_id=report.pk).exists())
        self.assertFalse(Notification.objects.filter(
            user=self.member, event='COMMUNITY_REPORT_SUBMITTED').exists())

    def test_non_pending_report_does_not_notify(self):
        with self.captureOnCommitCallbacks(execute=True):
            self._report(status='RESOLVED')
        self.assertFalse(Notification.objects.filter(
            event='COMMUNITY_REPORT_SUBMITTED').exists())


class BackfillTests(TestCase):
    def setUp(self):
        self.author = media_director('s31_bf_director')
        self.published_article = Campaign.objects.create(
            author=self.author, title='Live story', slug='live-story',
            content='Body', status='PUBLISHED',
            published_at=timezone.now())
        self.draft_article = Campaign.objects.create(
            author=self.author, title='Draft story', slug='draft-story',
            content='Body', status='DRAFT')
        self.opportunity = Opportunity.objects.create(
            title='Live Opp', slug='live-opp', provider='NGO',
            description='Desc', status='OPEN')
        self.voice_post = CommunityVoicePost.objects.create(
            title='Live voice', body='Quote', attribution='Aisha Bello',
            source_url='https://facebook.com/example/posts/99',
            category='EDUCATION', status='PUBLISHED',
            published_at=timezone.now())

    def _item(self, key, kind, state, **kw):
        return Item.objects.create(key=key, kind=kind, title=key,
                                   state=state, **kw)

    def test_backfill_moves_only_live_linked_items(self):
        live_news = self._item('bf-1', 'NEWS', 'WAITING',
                               article=self.published_article)
        draft_news = self._item('bf-2', 'NEWS', 'WAITING',
                                article=self.draft_article)
        unlinked = self._item('bf-3', 'NEWS', 'HANDED_OFF')
        live_opp = self._item('bf-4', 'OPPORTUNITY', 'HANDED_OFF',
                              opportunity=self.opportunity)
        live_voice = self._item('bf-5', 'VOICE', 'REVIEW',
                                source_url='https://facebook.com/example/posts/99')
        other_kind = self._item('bf-6', 'REPORT_EDIT', 'WAITING',
                                article=self.published_article)
        dismissed = self._item('bf-7', 'NEWS', 'DISMISSED',
                               article=self.published_article)

        module = importlib.import_module(
            'editorial.migrations.0006_item_applied_published_backfill')
        module.backfill_published_items(apps, None)

        for item, expected in [(live_news, 'APPLIED'), (draft_news, 'WAITING'),
                               (unlinked, 'HANDED_OFF'), (live_opp, 'APPLIED'),
                               (live_voice, 'APPLIED'),
                               (other_kind, 'WAITING'),
                               (dismissed, 'DISMISSED')]:
            item.refresh_from_db()
            self.assertEqual(item.state, expected, item.key)
