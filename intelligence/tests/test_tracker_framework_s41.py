"""§41 — Project Tracker framework corrections: the full Part IV entry
structure, the 15-status framework vocabulary (legacy codes preserved),
Pending-review default + public gate, promise<->project linking that
never auto-fulfils, finance fields, geography never guessed, duplicate
prevention, and the new staff-API direct-create endpoint.

§43 update: the entry forms were slimmed (ProjectCreateForm for
registration, a trimmed ProjectForm for desk edits) and tracker entry
moved off the Editorial Assistant page onto the Director of Media
dashboard. Tests that pinned the old bloated forms or the old entry
point were updated in place and marked §43.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from editorial.tests.helpers import (
    assistant_media, general_member, make_user, media_director,
)
from intelligence import projects as project_service
from intelligence.forms import (
    ProjectCreateForm, ProjectForm, ProjectStatusForm,
)
from intelligence.models import (
    FRAMEWORK_PROJECT_STATUSES, LEGACY_PROJECT_STATUS_MAP, PROJECT_STATUSES,
    Project,
)
from leadership.models import LGA
from story_intelligence.models import Institution, Promise

from .helpers import seed_directory


def project_data(lga, institution, **overrides):
    data = {
        'title': 'Reconstruction of Jega Township Roads',
        'summary': 'Rebuild the township roads of Jega.',
        'description': 'Full scope: drainage, surfacing and markings.',
        'sector': 'INFRASTRUCTURE',
        'category': 'ROAD',
        'project_type': 'REHABILITATION',
        'institution': institution.pk,
        'sponsor': 'Kebbi State Government',
        'funding_source': 'State government',
        'contractor_name': 'Jega Works Ltd',
        'delivery_partner': '',
        'beneficiaries': 'Residents of Jega town.',
        'approved_budget': '250000000.00',
        'contract_amount': '240000000.00',
        'funding_allocation': '250000000.00',
        'funding_released': '120000000.00',
        'expenditure_recorded': '80000000.00',
        'financial_source': 'Budget',
        'financial_verification_status': 'OFFICIALLY_DOCUMENTED',
        'announcement_date': '2026-08-01',
        'approval_date': '2026-08-20',
        'award_date': '2026-09-01',
        'commencement_date': '2026-09-15',
        'expected_completion_date': '2027-06-30',
        'initial_scope': '12 km of township roads with drainage.',
        'physical_progress': '6 km surfaced.',
        'financial_progress': 'One third of the released funds spent.',
        'completed_components': '6 km surfaced.',
        'outstanding_components': '6 km plus drainage outstanding.',
        'implementation_challenges': 'Rains slowed work in October.',
        'quality_observations': 'Surfacing inspected and sound.',
        'beneficiary_feedback': 'Traders report faster movement.',
        'source_url': 'https://example.org/jega-roads',
        'verification_method': 'SITE_VISIT',
        'verification_limitations': 'The northern stretch was not visited.',
        'public_display': 'PENDING_REVIEW',
        'lga': lga.pk,
        'geographical_scope': 'LGA',
    }
    data.update(overrides)
    return data


class ProjectFixture(TestCase):
    def setUp(self):
        seed_directory()
        self.director = media_director('s41p_director')
        self.assistant = assistant_media('s41p_assistant')
        self.member = general_member('s41p_member')
        self.jega = LGA.objects.get(name='Jega')
        self.argungu = LGA.objects.get(name='Argungu')
        self.institution = Institution.objects.create(
            name='Kebbi State Ministry of Works', kind='MINISTRY')


class ProjectFormFrameworkTests(ProjectFixture):
    # §43: registration is tested through ProjectCreateForm (the slim
    # seven-field form); the framework fields stay on the model and
    # the full §41 payload still validates because the create form
    # reads the fields it carries and ignores the rest.
    def test_full_framework_form_is_valid(self):
        form = ProjectCreateForm(project_data(self.jega, self.institution))
        self.assertTrue(form.is_valid(), form.errors)

    def test_required_fields(self):
        for missing in ('title', 'category'):
            data = project_data(self.jega, self.institution)
            data.pop(missing)
            self.assertFalse(ProjectCreateForm(data).is_valid(),
                             f'{missing} should be required')

    def test_duplicate_blocked_same_title_and_location(self):
        form = ProjectCreateForm(project_data(self.jega, self.institution))
        self.assertTrue(form.is_valid(), form.errors)
        project_service.create_project(
            self.director, **dict(form.cleaned_data))
        again = ProjectCreateForm(project_data(self.jega, self.institution))
        self.assertFalse(again.is_valid())
        self.assertIn('already recorded', str(again.non_field_errors()))

    def test_same_title_in_another_lga_is_allowed(self):
        form = ProjectCreateForm(project_data(self.jega, self.institution))
        self.assertTrue(form.is_valid(), form.errors)
        project_service.create_project(
            self.director, **dict(form.cleaned_data))
        other = ProjectCreateForm(project_data(self.argungu, self.institution))
        self.assertTrue(other.is_valid(), other.errors)

    def test_new_record_defaults_to_pending_review(self):
        project = project_service.create_project(
            self.director, title='Pending project', lga=self.jega,
            institution=self.institution)
        self.assertEqual(project.public_display, 'PENDING_REVIEW')


class ProjectStatusFrameworkTests(ProjectFixture):
    def test_all_fifteen_framework_statuses_offered(self):
        expected = {'PROPOSED', 'ANNOUNCED', 'APPROVED', 'BUDGETED',
                    'CONTRACT_AWARDED', 'FUNDED', 'IN_PROGRESS_VERIFIED',
                    'SUSPENDED', 'DELAYED', 'COMPLETED_VERIFICATION_PENDING',
                    'COMPLETED_VERIFIED', 'OPERATIONAL', 'ABANDONED',
                    'CANCELLED', 'UNKNOWN'}
        offered = {value for value, _ in FRAMEWORK_PROJECT_STATUSES}
        self.assertEqual(offered, expected)
        for code in expected:
            self.assertTrue(ProjectStatusForm({'status': code}).is_valid(), code)

    def test_legacy_statuses_still_valid_and_mapped(self):
        codes = dict(PROJECT_STATUSES)
        for legacy in ('AWARDED_DOCUMENTED', 'NOT_STARTED', 'IN_PROGRESS',
                       'REPORTED_ABANDONED', 'VERIFIED_ABANDONED',
                       'COMPLETED_AWAITING', 'DISPUTED'):
            self.assertIn(legacy, codes)
        self.assertEqual(LEGACY_PROJECT_STATUS_MAP['AWARDED_DOCUMENTED'],
                         'CONTRACT_AWARDED')
        self.assertEqual(LEGACY_PROJECT_STATUS_MAP['VERIFIED_ABANDONED'],
                         'ABANDONED')
        self.assertEqual(LEGACY_PROJECT_STATUS_MAP['COMPLETED_AWAITING'],
                         'COMPLETED_VERIFICATION_PENDING')
        self.assertEqual(LEGACY_PROJECT_STATUS_MAP['DISPUTED'], 'UNKNOWN')

    def test_framework_status_change_writes_history(self):
        project = project_service.create_project(
            self.director, title='Status project', lga=self.jega,
            institution=self.institution)
        project_service.set_project_status(
            project, 'APPROVED', self.director, note='Council approved it.')
        project.refresh_from_db()
        self.assertEqual(project.status, 'APPROVED')
        self.assertTrue(project.milestones.filter(
            status_after='APPROVED').exists())


class ProjectGeographyTests(ProjectFixture):
    def test_location_is_never_guessed(self):
        project = project_service.create_project(
            self.director, title='Statewide project',
            institution=self.institution)
        self.assertEqual(project.geographical_scope, '')
        self.assertIsNone(project.lga)
        self.assertFalse(project.location_needs_review)

    def test_multi_lga_support(self):
        project = project_service.create_project(
            self.director, title='Two-LGA project', lga=self.jega,
            institution=self.institution)
        project.extra_lgas.add(self.argungu)
        self.assertIn('Argungu', project.location_label())
        self.assertIn('Jega', project.location_label())


class ProjectPublicGateTests(ProjectFixture):
    def setUp(self):
        super().setUp()
        self.pending = project_service.create_project(
            self.director, title='Pending project', lga=self.jega,
            institution=self.institution)
        self.approved = project_service.create_project(
            self.director, title='Approved project', lga=self.jega,
            institution=self.institution)
        self.approved.public_display = 'APPROVED'
        self.approved.approved_budget = Decimal('250000000.00')
        self.approved.funding_released = Decimal('120000000.00')
        self.approved.physical_progress = '6 km surfaced.'
        self.approved.outstanding_components = '6 km outstanding.'
        self.approved.beneficiary_feedback = 'Traders report faster movement.'
        self.approved.last_verification_date = date(2026, 12, 1)
        self.approved.verification_limitations = 'The northern stretch was not visited.'
        self.approved.save()

    def test_pending_record_is_not_public(self):
        self.assertEqual(
            self.client.get(reverse('projects:detail', args=[self.pending.pk])).status_code,
            404)
        listing = self.client.get(reverse('projects:list'))
        self.assertNotContains(listing, 'Pending project')

    def test_approved_detail_shows_part_vi_sections(self):
        response = self.client.get(
            reverse('projects:detail', args=[self.approved.pk]))
        self.assertEqual(response.status_code, 200)
        for section in ('Funding status', 'Implementation progress',
                        'Outstanding work', 'Beneficiary impact',
                        'Last verified', 'KPN Editorial Note'):
            self.assertContains(response, section)

    def test_editorial_index_links_the_project_register(self):
        # §43: tracker entry moved OFF the Editorial Assistant page to
        # the Director of Media dashboard — the card and its register
        # link must no longer appear here.
        self.client.force_login(self.director)
        response = self.client.get(reverse('editorial:index'))
        self.assertEqual(response.status_code, 200)
        # (The base navigation keeps its public "Project Tracker" link;
        # what §43 removed is the desk card and its register link.)
        self.assertNotContains(response, 'Manage Project Tracker')
        self.assertNotContains(response, 'Register a project')
        self.assertNotContains(response, reverse('intelligence:project_new'))


class ProjectStaffApiTests(ProjectFixture):
    def test_direct_create_endpoint(self):
        # §43: the direct-create endpoint validates through the slim
        # ProjectCreateForm — the seven register fields only. The
        # finance/framework fields stay on the model (set via the
        # desk/admin), they are no longer entry-form fields.
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user=self.director)
        response = client.post(
            reverse('intel-project-create'), {
                'title': 'Reconstruction of Jega Township Roads',
                'summary': 'Rebuild the township roads of Jega.',
                'category': 'ROAD',
                'institution': self.institution.pk,
                'lga': self.jega.pk,
                'source_url': 'https://example.org/jega-roads',
                'expected_completion_date': '2027-06-30',
            }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        project = Project.objects.get(pk=response.data['id'])
        self.assertEqual(project.public_display, 'PENDING_REVIEW')
        self.assertEqual(project.status, 'ANNOUNCED')
        self.assertEqual(project.category, 'ROAD')
        self.assertEqual(project.source_url, 'https://example.org/jega-roads')
        self.assertEqual(str(project.expected_completion_date), '2027-06-30')

    def test_direct_create_forbidden_without_capability(self):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user=self.member)
        response = client.post(
            reverse('intel-project-create'),
            project_data(self.jega, self.institution), format='json')
        self.assertEqual(response.status_code, 403)

    def test_link_endpoint_never_changes_promise_status(self):
        from rest_framework.test import APIClient
        promise = Promise.objects.create(
            institution=self.institution, title='Electrify Augie',
            description='x', announced_on='2026-09-15',
            created_by=self.director)
        project = project_service.create_project(
            self.director, title='Augie solar', lga=self.jega,
            institution=self.institution)
        client = APIClient()
        client.force_authenticate(user=self.director)
        response = client.post(
            reverse('intel-project-promise-link', args=[project.pk]),
            {'promise_id': promise.pk, 'fulfilment_assessment': 'FULFILS',
             'assessment_note': 'Covers Augie fully.'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        promise.refresh_from_db()
        self.assertEqual(promise.status, 'ANNOUNCED')
        self.assertEqual(response.data['fulfilment_assessment'], 'FULFILS')
        # Unlink removes only the link.
        response = client.delete(reverse(
            'intel-project-promise-unlink', args=[project.pk, promise.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Promise.objects.filter(pk=promise.pk).exists())
        self.assertTrue(Project.objects.filter(pk=project.pk).exists())

    def test_public_api_hides_pending_records(self):
        from rest_framework.test import APIClient
        project = project_service.create_project(
            self.director, title='API pending', lga=self.jega,
            institution=self.institution)
        client = APIClient()
        self.assertEqual(client.get(reverse('project-list')).status_code, 200)
        self.assertNotContains(client.get(reverse('project-list')), 'API pending')
        self.assertEqual(
            client.get(reverse('project-detail', args=[project.pk])).status_code, 404)


class ProjectDeskDetailRobustnessTests(ProjectFixture):
    def test_desk_detail_renders_without_creator(self):
        # §41: created_by is nullable on Project. A record without a
        # creator (e.g. imported) must not 500 the desk detail page —
        # the "Registered by" line used to dereference it unguarded.
        project = project_service.create_project(
            self.director, title='No creator project', lga=self.jega,
            institution=self.institution)
        Project.objects.filter(pk=project.pk).update(created_by=None)
        self.client.force_login(self.director)
        response = self.client.get(
            reverse('intelligence:project_detail', args=[project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No creator project')
