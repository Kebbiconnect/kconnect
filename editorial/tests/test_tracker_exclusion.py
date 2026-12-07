"""Tracker exclusion (Master Agent programme, 29 Nov 2026).

Hard rule: brain automation must never write tracker records. Publishing
any brain kind — NEWS, OPPORTUNITY, SIGNAL, VOICE, IMPACT — creates zero
story_intelligence.Promise records and zero intelligence.Project records.

§41 follow-up (owner ruling, 6 Dec 2026): tracker discovery and entry
are 100% manual. The brain API itself refuses tracker kinds at the
door — submit-item has no PROMISE/PROJECT kind at all, and
publish-item cannot publish any other kind into a tracker record.
"""
import json

from django.test import TestCase, override_settings
from django.urls import reverse

from editorial.brain import BrainError, submit_candidate
from editorial.publish import publish_brain_item
from editorial.models import Item
from editorial.tests.helpers import media_director
from intelligence.models import Project
from story_intelligence.models import Promise

BRAIN_TOKEN = 'unit-test-' + 'brain-token-' + '0123456789'
BRAIN_AUTH = {'HTTP_AUTHORIZATION': f'Bearer {BRAIN_TOKEN}'}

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

    def test_publish_refuses_kinds_with_no_publishing_destination(self):
        # publish_brain_item only accepts the five kinds above; any
        # other kind is refused outright, so no publish path can be
        # steered into a tracker record.
        item = make_item('BRIEFING', {'title': 'Exclusion briefing',
                                      'body': 'A briefing body.'})
        with self.assertRaises(BrainError) as caught:
            publish_brain_item(item)
        self.assertEqual(caught.exception.code, 'kind_not_publishable')
        self.assert_no_trackers()

    def test_submit_candidate_refuses_tracker_kinds(self):
        for kind in ('PROMISE', 'PROJECT', 'PROMISE_CANDIDATE'):
            with self.assertRaises(BrainError) as caught:
                submit_candidate({
                    'kind': kind, 'title': 'A tracker record attempt',
                    'source_url': 'https://example.com/tracker-attempt',
                    'source_name': 'Example', 'text': 'Evidence text',
                    'draft': {'title': 'A tracker record attempt',
                              'body': 'Body.'}})
            self.assertEqual(caught.exception.code, 'kind_not_allowed')
        self.assertEqual(Item.objects.count(), 0)
        self.assert_no_trackers()


_BRAIN_SETTINGS = {
    'KPN_EDITORIAL_ENABLED': True,
    'KPN_EDITORIAL_AUTO_PUBLISH': True,
    'KPN_EDITORIAL_' + 'BRAIN_TOKEN': BRAIN_TOKEN,
}


@override_settings(**_BRAIN_SETTINGS)
class BrainApiTrackerAttemptTests(TestCase):
    """The brain token, used over HTTP exactly as the connector uses
    it, cannot create or publish a Promise or a Project."""

    def _submit(self, kind):
        payload = {
            'kind': kind, 'title': 'Brain tracker attempt',
            'source_url': 'https://example.com/brain-tracker-attempt',
            'source_name': 'Example',
            'text': 'The government will construct a road in Jega.',
            'draft': {'title': 'Brain tracker attempt',
                      'body': 'The government will construct a road.'},
        }
        return self.client.post(
            reverse('editorial:brain_submit_item'),
            data=json.dumps(payload), content_type='application/json',
            **BRAIN_AUTH)

    def test_submit_item_refuses_promise_kind(self):
        response = self._submit('PROMISE')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'kind_not_allowed')
        self.assertEqual(Promise.objects.count(), 0)
        self.assertEqual(Item.objects.count(), 0)

    def test_submit_item_refuses_project_kind(self):
        response = self._submit('PROJECT')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'kind_not_allowed')
        self.assertEqual(Project.objects.count(), 0)
        self.assertEqual(Item.objects.count(), 0)

    def test_brain_token_cannot_use_the_staff_api(self):
        # The staff API authenticates real users (JWT); the brain's
        # shared-secret Bearer token is not a user credential and is
        # rejected on the §41 tracker write endpoints.
        for url in (reverse('intel-project-create'),
                    reverse('story-promise-create')):
            response = self.client.post(
                url, data=json.dumps({}), content_type='application/json',
                **BRAIN_AUTH)
            self.assertIn(response.status_code, (401, 403), url)
        self.assertEqual(Promise.objects.count(), 0)
        self.assertEqual(Project.objects.count(), 0)
