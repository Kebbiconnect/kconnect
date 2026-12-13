"""§59 (owner, 13 Dec 2026): filter/card cleanup.

Newsroom and Opportunities keep ONLY the category filter (Sports
included); Community Hub keeps ONLY the Types filter. Page search
bars and every other filter control are removed — the site search
at the top covers searching — and old filter URL parameters degrade
gracefully (page loads, dead parameters ignored, never a silent
hidden filter). Impact & Metrics is the geographic map plus the
Kebbi State LGA listing only: all measurement cards removed and no
internal data public (member counts and the rest stay with the ICT
Admin and President); each LGA shows only already-public records.
"""
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from campaigns.models import Campaign
from core.models import CommunityInitiative, Opportunity
from intelligence.models import ArticleLocation, Project
from leadership.models import LGA, Ward, Zone
from staff.models import User
from story_intelligence.models import Institution, Promise


def make_author():
    author, _ = User.objects.get_or_create(
        username='s59_author',
        defaults={'phone': 's59_author', 'role': 'GENERAL',
                  'status': 'PENDING'})
    return author


def make_article(title, slug, category='GENERAL'):
    return Campaign.objects.create(
        author=make_author(), title=title, slug=slug, category=category,
        content='Body.', status='PUBLISHED',
        published_at=timezone.now())


def make_opp(slug, category='SCHOLARSHIP', status='OPEN', **kw):
    return Opportunity.objects.create(
        title=slug.replace('-', ' ').title(), slug=slug,
        provider='Provider', category=category,
        description='Description.',
        application_link='https://example.org/apply',
        deadline='2027-06-01', status=status, **kw)


class NewsroomCategoryOnlyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_article('Dambe final', 's59-dambe', category='SPORTS')
        make_article('Road repairs', 's59-roads',
                     category='INFRASTRUCTURE')

    def test_only_category_control_rendered(self):
        response = self.client.get(reverse('campaigns:newsroom'))
        self.assertContains(response, 'aria-label="Filter by category"')
        self.assertContains(response, '>Sports</option>')
        for gone in ('aria-label="Search articles"',
                     'aria-label="Filter by LGA"',
                     'aria-label="Filter by verification status"',
                     'aria-label="Filter by source"',
                     'name="date_from"', 'name="date_to"'):
            self.assertNotContains(response, gone)

    def test_category_filter_still_works_including_sports(self):
        response = self.client.get(reverse('campaigns:newsroom'),
                                   {'category': 'SPORTS'})
        self.assertContains(response, 'Dambe final')
        self.assertNotContains(response, 'Road repairs')

    def test_old_filter_params_degrade_gracefully(self):
        response = self.client.get(
            reverse('campaigns:newsroom'),
            {'q': 'Dambe', 'lga': 'abc', 'status': 'VERIFIED',
             'source': 'community', 'date_from': 'bad',
             'date_to': '2020-01-01'})
        self.assertEqual(response.status_code, 200)
        # Dead parameters are ignored, not silently applied.
        self.assertContains(response, 'Dambe final')
        self.assertContains(response, 'Road repairs')

    def test_tag_filter_still_works(self):
        response = self.client.get(reverse('campaigns:newsroom'),
                                   {'tag': 'sports'})
        self.assertContains(response, 'Dambe final')
        self.assertNotContains(response, 'Road repairs')


class OpportunitiesCategoryOnlyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_opp('s59-scholarship', category='SCHOLARSHIP')
        make_opp('s59-job', category='JOB')

    def test_only_category_control_rendered(self):
        response = self.client.get(reverse('core:opportunities'))
        self.assertContains(response, 'aria-label="Filter by category"')
        for gone in ('aria-label="Search opportunities"',
                     'aria-label="Filter by status"',
                     'aria-label="Filter by LGA"'):
            self.assertNotContains(response, gone)

    def test_category_filter_works(self):
        response = self.client.get(reverse('core:opportunities'),
                                   {'category': 'JOB'})
        slugs = [o.slug for o in response.context['regular_opps']]
        self.assertEqual(slugs, ['s59-job'])

    def test_old_filter_params_degrade_gracefully(self):
        response = self.client.get(
            reverse('core:opportunities'),
            {'q': 'nothing-matches-this', 'status': 'OPEN',
             'lga': '99999'})
        self.assertEqual(response.status_code, 200)
        slugs = sorted(o.slug for o in response.context['regular_opps'])
        self.assertEqual(slugs, ['s59-job', 's59-scholarship'])


class CommunityTypesOnlyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        CommunityInitiative.objects.create(
            title='S59 Borehole Project', category='PROJECT',
            status='ACTIVE', description='Synthetic.',
            location_text='Jega')
        CommunityInitiative.objects.create(
            title='S59 Health Outreach', category='WELFARE',
            status='ACTIVE', description='Synthetic.',
            location_text='Jega')

    def test_only_types_control_rendered(self):
        response = self.client.get(reverse('core:community'))
        self.assertContains(response, 'aria-label="Filter by type"')
        self.assertContains(response, 'All types')
        for gone in ('aria-label="Search initiatives"',
                     'aria-label="Filter by stage"',
                     'aria-label="Filter by LGA"'):
            self.assertNotContains(response, gone)

    def test_types_filter_works(self):
        response = self.client.get(reverse('core:community'),
                                   {'category': 'WELFARE'})
        self.assertContains(response, 'S59 Health Outreach')
        self.assertNotContains(response, 'S59 Borehole Project')

    def test_old_filter_params_degrade_gracefully(self):
        response = self.client.get(
            reverse('core:community'),
            {'q': 'nothing-matches-this', 'status': 'COMPLETED',
             'lga': '99999'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'S59 Borehole Project')
        self.assertContains(response, 'S59 Health Outreach')


class ImpactPublicOnlyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        zone, _ = Zone.objects.get_or_create(name='S59 Zone')
        cls.lga, _ = LGA.objects.get_or_create(name='Jega', zone=zone)
        cls.ward, _ = Ward.objects.get_or_create(
            name='Jega Ward', lga=cls.lga)
        # Internal data that must never reach the public page.
        User.objects.create_user(
            username='s59_member', phone='s59_member', role='GENERAL',
            status='VERIFIED', lga=cls.lga, ward=cls.ward,
            first_name='Internal', last_name='Memberperson')
        article = make_article('Jega story', 's59-jega-story')
        ArticleLocation.objects.create(
            article=article, lga=cls.lga, kind='MANUAL')
        CommunityInitiative.objects.create(
            title='Jega Initiative', category='PROJECT',
            status='ACTIVE', description='Synthetic.',
            location_text='Jega', lga=cls.lga)
        institution = Institution.objects.create(
            name='S59 Institution', kind='AGENCY')
        Promise.objects.create(
            institution=institution, title='Approved promise',
            description='Synthetic.',
            announced_on=timezone.localdate(), lga=cls.lga,
            status='ANNOUNCED', public_display='APPROVED')
        Promise.objects.create(
            institution=institution, title='Pending promise',
            description='Synthetic.',
            announced_on=timezone.localdate(), lga=cls.lga,
            status='ANNOUNCED', public_display='PENDING_REVIEW')
        Project.objects.create(
            title='Approved project', description='Synthetic.',
            category='ROAD', lga=cls.lga, status='IN_PROGRESS',
            public_display='APPROVED', project_code='S59-PRJ-1')
        Project.objects.create(
            title='Restricted project', description='Synthetic.',
            category='ROAD', lga=cls.lga, status='IN_PROGRESS',
            public_display='RESTRICTED', project_code='S59-PRJ-2')
        make_opp('s59-jega-opp', lga=cls.lga)
        make_opp('s59-closed-opp', status='CLOSED', lga=cls.lga)

    def test_no_measurement_cards_or_internal_data(self):
        response = self.client.get(reverse('core:impact'))
        self.assertEqual(response.status_code, 200)
        for gone in ('Measurement', 'Network Reach',
                     'Organizational Performance', 'How we count',
                     'verified member', 'Verified members',
                     'Wards with members', 'Memberperson',
                     'Documented impact stories', 'Be Part of the Impact',
                     'kpn-metric-card'):
            self.assertNotContains(response, gone)
        for key in ('metric_groups', 'verified_members',
                    'trusted_reporters', 'reports_submitted',
                    'impact_stories'):
            self.assertNotIn(key, response.context)

    def test_map_and_lga_listing_remain_with_public_counts(self):
        response = self.client.get(reverse('core:impact'))
        self.assertContains(response, 'kpn-cov-svg')
        self.assertContains(response, 'kpn-cov-list')
        self.assertContains(response, 'Jega')
        row = {r['lga'].name: r
               for r in response.context['coverage_rows']}['Jega']
        self.assertEqual(row['members'], 1)  # §60 per-LGA count
        self.assertIsNone(row['wards_active'])
        self.assertEqual(row['stories'], 1)
        self.assertEqual(row['initiatives'], 1)
        # Only APPROVED tracker records count publicly (§41 gate).
        self.assertEqual(row['promises'], 1)
        self.assertEqual(row['projects'], 1)
        # Only open opportunities count.
        self.assertEqual(row['opportunities'], 1)
        self.assertEqual(row['strength'], 5)
        self.assertContains(response, '1 open opportunity')

    def test_selected_lga_panel_public_only(self):
        response = self.client.get(reverse('core:impact'),
                                   {'lga': self.lga.pk})
        self.assertContains(response, '5 of 5 record types present')
        self.assertContains(response, 'Open opportunities')
        self.assertNotContains(response, 'Verified members')

    def test_public_api_has_no_internal_data(self):
        response = self.client.get('/api/v1/impact/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        for key in ('verified_members', 'trusted_reporters',
                    'community_reports', 'active_lgas',
                    'active_wards', 'groups'):
            self.assertNotIn(key, data)
        jega = [r for r in data['coverage']['lgas']
                if r['lga_name'] == 'Jega'][0]
        self.assertEqual(jega['members'], 1)  # §60 per-LGA count
        self.assertEqual(jega['opportunities'], 1)
