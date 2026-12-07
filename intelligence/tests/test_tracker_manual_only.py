"""§41 follow-up — the trackers are MANUAL-ONLY (owner ruling,
6 Dec 2026).

Promise Tracker and Project Tracker discovery and entry are 100%
manual: the owner and his team find everything themselves and fill
every entry themselves. These tests pin the lock:

(a) the intelligence cycle, its processing command and field-report
    post-processing create NO PromiseCandidate, Promise or Project
    records — automated discovery/drafting is switched off;
(b) anonymous callers and authenticated users without the tracker
    capabilities are refused on every tracker write endpoint,
    including the §41 staff-API additions;
(c) a human with the right capability can still create a record,
    and it lands in Pending review.
"""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from editorial.tests.helpers import (
    general_member, make_user, media_director,
)
from intelligence import cycle, promise_detection
from intelligence.models import (
    IntelligenceCategory, Project, PromiseCandidate,
)
from leadership.models import LGA
from story_intelligence.models import Institution, Promise

from .helpers import seed_directory
from .test_processing import make_item, make_source
from .test_promise_detection import COMMITMENT_TEXT
from story_intelligence.tests.test_tracker_framework_s41 import promise_data
from intelligence.tests.test_tracker_framework_s41 import project_data


class ManualOnlyFixture(TestCase):
    def setUp(self):
        seed_directory()
        self.director = media_director('mo_director')
        self.member = general_member('mo_member')
        self.jega = LGA.objects.get(name='Jega')
        self.institution = Institution.objects.create(
            name='Kebbi State Ministry of Works', kind='MINISTRY')


class CycleManualOnlyTests(ManualOnlyFixture):
    """(a) No automated path discovers or drafts tracker records."""

    def setUp(self):
        super().setUp()
        self.source = make_source()
        self._saved_connectors = dict(cycle.CONNECTORS)
        cycle.CONNECTORS.clear()

    def tearDown(self):
        cycle.CONNECTORS.clear()
        cycle.CONNECTORS.update(self._saved_connectors)

    def assert_no_tracker_records(self):
        self.assertEqual(PromiseCandidate.objects.count(), 0)
        self.assertEqual(Promise.objects.count(), 0)
        self.assertEqual(Project.objects.count(), 0)

    def test_full_cycle_creates_no_tracker_records(self):
        make_item(self.source, 'Government will construct roads in Jega',
                  text=COMMITMENT_TEXT)
        run = cycle.run_cycle()
        self.assertEqual(run.status, 'COMPLETED')
        self.assert_no_tracker_records()

    def test_process_intelligence_command_creates_no_tracker_records(self):
        make_item(self.source, 'Government will construct roads in Jega',
                  text=COMMITMENT_TEXT)
        out = StringIO()
        call_command('process_intelligence', stdout=out)
        self.assertIn('promise candidates 0', out.getvalue())
        self.assert_no_tracker_records()

    def test_field_report_creates_no_candidate(self):
        reporter = make_user('mo_reporter', title=None, role='GENERAL',
                             is_trusted_reporter=True)
        education = IntelligenceCategory.objects.get(slug='education')
        self.client.force_login(reporter)
        response = self.client.post(reverse('intelligence:field_report_new'), {
            'headline': 'Government will construct a school in Jega',
            'report_text': COMMITMENT_TEXT,
            'lga': self.jega.pk,
            'category': education.pk,
            'occurred_at': '2026-11-23T09:30',
        })
        self.assertEqual(response.status_code, 302)
        self.assert_no_tracker_records()


class TrackerEndpointRefusalTests(ManualOnlyFixture):
    """(b) Anonymous and non-capability callers are refused on every
    tracker write endpoint, §41 additions included."""

    def setUp(self):
        super().setUp()
        self.promise = Promise.objects.create(
            institution=self.institution, title='Rebuild Jega road',
            description='x', announced_on='2026-09-15',
            created_by=self.director)
        from intelligence import projects as project_service
        self.project = project_service.create_project(
            self.director, title='Jega roads', lga=self.jega,
            institution=self.institution)
        # A candidate on file (created directly through the detector
        # function, as legacy rows were) so confirm/dismiss refusals
        # are exercised against a real record.
        pub_item = make_item(make_source(), 'Roads programme announced',
                             text=COMMITMENT_TEXT)
        candidates = promise_detection.detect_for_publication(pub_item)
        self.candidate = candidates[0]

    def write_urls(self):
        p, j = self.promise.pk, self.project.pk
        return [
            ('POST', reverse('intel-project-create')),
            ('POST', reverse('story-promise-create')),
            ('PATCH', reverse('story-promise-desk-detail', args=[p])),
            ('POST', reverse('story-promise-update', args=[p])),
            ('POST', reverse('story-promise-status', args=[p])),
            ('POST', reverse('intel-project-promise-link', args=[j])),
            ('DELETE', reverse('intel-project-promise-unlink',
                               args=[j, p])),
            ('POST', reverse('intel-project-status', args=[j])),
            ('POST', reverse('intel-project-milestone', args=[j])),
            ('POST', reverse('intel-project-evidence', args=[j])),
            ('POST', reverse('intel-project-from-unit',
                             args=['cluster', 1])),
            ('POST', reverse('intel-promise-candidate-confirm',
                             args=[self.candidate.pk])),
            ('POST', reverse('intel-promise-candidate-dismiss',
                             args=[self.candidate.pk])),
        ]

    def _call(self, client, method, url):
        return getattr(client, method.lower())(url, {}, format='json')

    def test_anonymous_is_refused_everywhere(self):
        client = APIClient()
        for method, url in self.write_urls():
            response = self._call(client, method, url)
            self.assertIn(response.status_code, (401, 403),
                          f'{method} {url} -> {response.status_code}')
        self.assertEqual(Promise.objects.count(), 1)
        self.assertEqual(Project.objects.count(), 1)
        self.candidate.refresh_from_db()
        self.assertEqual(self.candidate.status, 'PENDING')

    def test_member_without_capability_is_refused_everywhere(self):
        client = APIClient()
        client.force_authenticate(user=self.member)
        for method, url in self.write_urls():
            response = self._call(client, method, url)
            self.assertEqual(response.status_code, 403,
                             f'{method} {url} -> {response.status_code}')
        self.assertEqual(Promise.objects.count(), 1)
        self.assertEqual(Project.objects.count(), 1)
        self.candidate.refresh_from_db()
        self.assertEqual(self.candidate.status, 'PENDING')

    def test_web_forms_refuse_a_member_without_capability(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse('intelligence:project_new'))
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse('intelligence:project_new'),
            project_data(self.jega, self.institution))
        self.assertEqual(response.status_code, 403)
        response = self.client.get(
            reverse('story_intelligence:promise_create'))
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse('story_intelligence:promise_create'),
            promise_data(self.institution))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Promise.objects.count(), 1)
        self.assertEqual(Project.objects.count(), 1)


class HumanEntryStillWorksTests(ManualOnlyFixture):
    """(c) The human path is untouched: a capability holder creates
    records through the API and they land in Pending review."""

    def test_director_creates_a_promise_via_the_api(self):
        client = APIClient()
        client.force_authenticate(user=self.director)
        response = client.post(
            reverse('story-promise-create'),
            promise_data(self.institution), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        promise = Promise.objects.get(title='Rebuild the Argungu township road')
        self.assertEqual(promise.public_display, 'PENDING_REVIEW')
        self.assertEqual(promise.created_by, self.director)

    def test_director_creates_a_project_via_the_api(self):
        client = APIClient()
        client.force_authenticate(user=self.director)
        response = client.post(
            reverse('intel-project-create'),
            project_data(self.jega, self.institution), format='json')
        self.assertEqual(response.status_code, 201, response.data)
        project = Project.objects.get(pk=response.data['id'])
        self.assertEqual(project.public_display, 'PENDING_REVIEW')
        self.assertEqual(project.created_by, self.director)

    def test_director_links_a_promise_without_changing_its_status(self):
        from intelligence import projects as project_service
        promise = Promise.objects.create(
            institution=self.institution, title='Electrify Jega',
            description='x', announced_on='2026-09-15',
            created_by=self.director)
        project = project_service.create_project(
            self.director, title='Jega solar', lga=self.jega,
            institution=self.institution)
        client = APIClient()
        client.force_authenticate(user=self.director)
        response = client.post(
            reverse('intel-project-promise-link', args=[project.pk]),
            {'promise_id': promise.pk}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        promise.refresh_from_db()
        self.assertEqual(promise.status, 'ANNOUNCED')
        self.assertEqual(promise.public_display, 'PENDING_REVIEW')
