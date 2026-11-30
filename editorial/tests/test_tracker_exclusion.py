"""Tracker exclusion (Master Agent programme, 29 Nov 2026).

Hard rule: brain automation must never write tracker records. Publishing
any brain kind — NEWS, OPPORTUNITY, SIGNAL, VOICE, IMPACT — creates zero
story_intelligence.Promise records and zero intelligence.Project records.
"""
from django.test import TestCase

from editorial.publish import publish_brain_item
from editorial.models import Item
from editorial.tests.helpers import media_director
from intelligence.models import Project
from story_intelligence.models import Promise

FUTURE = '2027-06-30'
SIGNAL_BODY = ('Evidence: Queues are lengthening.\n'
               'Interpretation: Demand is rising.\n'
               'What is unknown: The cause is not yet established.\n'
               'What to watch: Repair announcements.')


def make_item(kind, draft, **kw):
    defaults = dict(
        key=f'excl-{kind.lower()}', kind=kind, title=draft['title'],
        state='REVIEW', source_url='https://example.com/source',
        original={'title': draft['title'], 'text': 'Evidence text',
                  'source_url': 'https://example.com/source',
                  'application_links': [{'url': 'https://example.com/apply'}]},
        draft=draft)
    defaults.update(kw)
    return Item.objects.create(**defaults)


class TrackerExclusionTests(TestCase):
    def setUp(self):
        self.director = media_director('excl_director')

    def assert_no_trackers(self):
        self.assertEqual(Promise.objects.count(), 0)
        self.assertEqual(Project.objects.count(), 0)

    def test_news_publish_creates_no_trackers(self):
        item = make_item('NEWS', {'title': 'Exclusion news story for trackers',
                                  'body': 'A news body.', 'category': 'GENERAL'})
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        self.assert_no_trackers()

    def test_opportunity_publish_creates_no_trackers(self):
        item = make_item('OPPORTUNITY', {
            'title': 'Exclusion opportunity for trackers', 'body': 'Apply now.',
            'provider': 'Example NGO', 'category': 'JOB',
            'application_link': 'https://example.com/apply', 'deadline': FUTURE})
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        self.assert_no_trackers()

    def test_signal_publish_creates_no_trackers(self):
        item = make_item('SIGNAL', {
            'title': 'Exclusion signal analysis for trackers', 'body': SIGNAL_BODY,
            'category': 'ENVIRONMENT', 'signal_category': 'HEALTH_SOCIAL',
            'signal_confidence': 'DEVELOPING',
            'signal_observation': 'Queues are lengthening.'})
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        self.assert_no_trackers()

    def test_voice_publish_creates_no_trackers(self):
        item = make_item('VOICE', {
            'title': 'Exclusion voice post for trackers',
            'body': '"We need better roads in our area."',
            'category': 'YOUTH', 'author': 'Aisha Bello',
            'platform': 'FACEBOOK', 'location_details': 'Birnin Kebbi'})
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        self.assert_no_trackers()

    def test_impact_publish_creates_no_trackers(self):
        item = make_item('IMPACT', {
            'title': 'Exclusion impact file for trackers', 'body': 'Her story.',
            'category': 'GENERAL', 'consent_confirmed': True,
            'consent_basis': 'WRITTEN'})
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        self.assert_no_trackers()
