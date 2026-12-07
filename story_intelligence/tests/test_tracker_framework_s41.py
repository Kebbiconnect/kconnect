"""§41 — Promise Tracker framework corrections: the full Part II entry
structure, the 11-status framework vocabulary (legacy codes preserved),
Pending-review default + public gate, promise<->project linking that
never auto-fulfils, geography never guessed, and duplicate prevention.

§43 update: the entry forms were slimmed (PromiseCreateForm for
recording, a trimmed PromiseForm for desk edits) and tracker entry
moved off the Editorial Assistant page onto the Director of Media
dashboard. Tests that pinned the old bloated forms or the old entry
point were updated in place and marked §43.
"""
from django.test import TestCase
from django.urls import reverse

from editorial.tests.helpers import (
    general_member, make_user, media_director,
)
from intelligence import projects as project_service
from intelligence.models import Project
from story_intelligence import services
from story_intelligence.forms import (
    PromiseCreateForm, PromiseForm, PromiseStatusForm,
)
from story_intelligence.models import Institution, Promise
from story_intelligence.services import PromiseError


def make_institution(name='Kebbi State Ministry of Works'):
    return Institution.objects.get_or_create(
        name=name, defaults={'kind': 'MINISTRY'})[0]


def promise_data(institution, **overrides):
    data = {
        'institution': institution.pk,
        'title': 'Rebuild the Argungu township road',
        'description': 'The government promised to rebuild the road.',
        'announced_by': 'The Governor',
        'official_position': 'Governor',
        'announced_on': '2026-09-15',
        'promise_type': 'NEW',
        'expected_outcome': 'A motorable road for Argungu town.',
        'baseline_problem': 'The township road is impassable in the rains.',
        'target_population': 'Residents of Argungu town.',
        'source_type': 'PRESS_STATEMENT',
        'source_title': 'Governor pledges Argungu road',
        'source_publisher': 'Kebbi State Government',
        'source_pub_date': '2026-09-15',
        'source_name': 'State House press release',
        'source_url': 'https://example.org/argungu-road',
        'verification_note': 'The pledge is documented; delivery not yet established.',
        'editorial_confidence': 'MODERATE',
        'outstanding_issues': 'No contractor or start date announced yet.',
        'next_verification_action': 'Ask the Ministry of Works for the award record.',
        'geographical_scope': 'LGA',
    }
    data.update(overrides)
    return data


class PromiseFormFrameworkTests(TestCase):
    # §43: creation is tested through PromiseCreateForm (the slim
    # nine-field form); the desk edit form keeps the same dedupe rule.
    def setUp(self):
        self.editor = media_director('s41_editor')
        self.institution = make_institution()

    def test_full_framework_form_is_valid(self):
        form = PromiseCreateForm(promise_data(self.institution))
        self.assertTrue(form.is_valid(), form.errors)

    def test_required_fields(self):
        for missing in ('title', 'description', 'announced_on', 'institution'):
            data = promise_data(self.institution)
            data.pop(missing)
            self.assertFalse(PromiseCreateForm(data).is_valid(),
                             f'{missing} should be required')

    def test_new_record_defaults_to_pending_review(self):
        form = PromiseCreateForm(promise_data(self.institution))
        self.assertTrue(form.is_valid(), form.errors)
        promise = form.save(commit=False)
        promise.created_by = self.editor
        promise.save()
        self.assertEqual(promise.public_display, 'PENDING_REVIEW')
        self.assertEqual(promise.status, 'ANNOUNCED')

    def test_duplicate_blocked_same_official_text_and_date(self):
        form = PromiseCreateForm(promise_data(self.institution))
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        again = PromiseCreateForm(promise_data(self.institution))
        self.assertFalse(again.is_valid())
        self.assertIn('already recorded', str(again.non_field_errors()))

    def test_same_title_on_a_different_date_is_allowed(self):
        form = PromiseCreateForm(promise_data(self.institution))
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        data = promise_data(self.institution, announced_on='2026-10-01')
        self.assertTrue(PromiseCreateForm(data).is_valid())

    def test_editing_the_same_record_does_not_trip_dedupe(self):
        form = PromiseCreateForm(promise_data(self.institution))
        self.assertTrue(form.is_valid(), form.errors)
        promise = form.save()
        edit = PromiseForm(promise_data(self.institution), instance=promise)
        self.assertTrue(edit.is_valid(), edit.errors)


class PromiseStatusFrameworkTests(TestCase):
    def test_all_eleven_framework_statuses_offered(self):
        expected = {'ANNOUNCED', 'AWAITING_IMPLEMENTATION_EVIDENCE',
                    'ACTION_REPORTED', 'IMPLEMENTATION_VERIFIED',
                    'PARTIALLY_DELIVERED', 'DELAYED', 'REVISED',
                    'FULFILLED_VERIFICATION_PENDING', 'FULFILLED_VERIFIED',
                    'DISCONTINUED_WITHDRAWN', 'UNCLEAR_UNDER_REVIEW'}
        offered = {value for value, _ in Promise.FRAMEWORK_STATUS_CHOICES}
        self.assertEqual(offered, expected)
        for code in expected:
            form = PromiseStatusForm({'status': code})
            self.assertTrue(form.is_valid(), code)

    def test_legacy_statuses_still_valid_and_mapped(self):
        codes = dict(Promise.STATUS_CHOICES)
        for legacy in ('DOCUMENTED', 'IN_PROGRESS', 'COMPLETED_VERIFIED',
                       'DISPUTED'):
            self.assertIn(legacy, codes)
        self.assertEqual(Promise.LEGACY_STATUS_MAP['DOCUMENTED'],
                         'AWAITING_IMPLEMENTATION_EVIDENCE')
        self.assertEqual(Promise.LEGACY_STATUS_MAP['COMPLETED_VERIFIED'],
                         'FULFILLED_VERIFIED')
        self.assertEqual(Promise.LEGACY_STATUS_MAP['DISPUTED'],
                         'UNCLEAR_UNDER_REVIEW')
        self.assertEqual(Promise.LEGACY_STATUS_MAP['IN_PROGRESS'],
                         'IMPLEMENTATION_VERIFIED')

    def test_fulfilled_verified_keeps_the_evidence_guard(self):
        editor = media_director('s41_guard')
        promise = Promise.objects.create(
            institution=make_institution(), title='Guarded promise',
            description='x', announced_on='2026-09-15', created_by=editor)
        with self.assertRaises(PromiseError):
            services.set_promise_status(
                promise, 'FULFILLED_VERIFIED', editor)


class PromiseGeographyTests(TestCase):
    def test_location_is_never_guessed(self):
        editor = media_director('s41_geo')
        promise = Promise.objects.create(
            institution=make_institution(), title='Statewide pledge',
            description='x', announced_on='2026-09-15', created_by=editor)
        self.assertEqual(promise.geographical_scope, '')
        self.assertIsNone(promise.lga)
        self.assertIsNone(promise.ward)
        self.assertIsNone(promise.community)
        self.assertFalse(promise.location_needs_review)

    def test_statewide_scope_and_unknown_location_flag(self):
        # §43: geographical_scope / location_needs_review left the
        # entry forms (they stay on the model); the record still
        # stores them exactly as set.
        promise = Promise.objects.create(
            institution=make_institution(), title='Statewide pledge',
            description='x', announced_on='2026-09-15',
            geographical_scope='STATEWIDE', location_needs_review=True)
        self.assertEqual(promise.geographical_scope, 'STATEWIDE')
        self.assertTrue(promise.location_needs_review)


class PromiseLinkingTests(TestCase):
    def setUp(self):
        from intelligence.tests.helpers import seed_directory
        seed_directory()
        self.editor = media_director('s41_link')
        self.institution = make_institution()
        self.promise = Promise.objects.create(
            institution=self.institution, title='Electrify Augie',
            description='x', announced_on='2026-09-15',
            created_by=self.editor)
        self.project = project_service.create_project(
            self.editor, title='Augie solar electrification',
            institution=self.institution)

    def test_linking_never_auto_fulfils(self):
        link, created = project_service.link_promise_to_project(
            self.project, self.promise, self.editor,
            assessment='FULFILS', note='Covers Augie fully.')
        self.assertTrue(created)
        self.promise.refresh_from_db()
        self.assertEqual(self.promise.status, 'ANNOUNCED')
        self.assertEqual(link.fulfilment_assessment, 'FULFILS')
        self.assertEqual(link.assessment_note, 'Covers Augie fully.')

    def test_unlink_removes_only_the_link(self):
        project_service.link_promise_to_project(
            self.project, self.promise, self.editor)
        self.assertTrue(project_service.unlink_promise_from_project(
            self.project, self.promise, self.editor))
        self.promise.refresh_from_db()
        self.assertEqual(self.promise.status, 'ANNOUNCED')
        self.assertTrue(Promise.objects.filter(pk=self.promise.pk).exists())
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())


class PromisePublicGateTests(TestCase):
    def setUp(self):
        self.editor = media_director('s41_pub')
        self.institution = make_institution()
        self.pending = Promise.objects.create(
            institution=self.institution, title='Pending promise',
            description='x', announced_on='2026-09-15',
            created_by=self.editor)
        self.approved = Promise.objects.create(
            institution=self.institution, title='Approved promise',
            description='The commitment, with outcome and gaps.',
            announced_on='2026-09-15', created_by=self.editor,
            public_display='APPROVED',
            expected_outcome='A finished road.',
            outstanding_issues='The final 2 km are undone.',
            last_reviewed='2026-12-01',
            verification_note='Award record seen; completion not yet verified.')

    def test_pending_record_is_not_public(self):
        self.assertEqual(
            self.client.get(reverse('promises:detail', args=[self.pending.pk])).status_code,
            404)
        listing = self.client.get(reverse('promises:list'))
        self.assertNotContains(listing, 'Pending promise')

    def test_approved_detail_shows_part_vi_sections(self):
        response = self.client.get(
            reverse('promises:detail', args=[self.approved.pk]))
        self.assertEqual(response.status_code, 200)
        for section in ('Expected outcome', 'What remains outstanding',
                        'Last reviewed', 'KPN Editorial Note'):
            self.assertContains(response, section)
        self.assertContains(response, 'A finished road.')
        self.assertContains(response, 'The final 2 km are undone.')

    def test_editorial_index_links_the_promise_desk(self):
        # §43: tracker entry moved OFF the Editorial Assistant page to
        # the Director of Media dashboard — the card and its create
        # link must no longer appear here.
        self.client.force_login(self.editor)
        response = self.client.get(reverse('editorial:index'))
        self.assertEqual(response.status_code, 200)
        # (The base navigation keeps its public "Promise Tracker" link;
        # what §43 removed is the desk card and its create link.)
        self.assertNotContains(response, 'Manage Promise Tracker')
        self.assertNotContains(response, 'Record a promise')
        self.assertNotContains(
            response, reverse('story_intelligence:promise_create'))

    def test_ordinary_member_sees_no_tracker_cards(self):
        member = general_member('s41_member')
        self.client.force_login(member)
        response = self.client.get(reverse('editorial:index'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Record a promise')
