"""Page-by-Page Upgrade · Priority 5 tests (brief §H, Impact & Metrics),
as narrowed by §59 (owner, 13 Dec 2026).

§59 removed every measurement card from the public Impact page and
all internal data with it: the page is the geographic map plus the
LGA listing, counting only already-public records. The metric
registry itself (core.metrics) is retained for internal use, so its
computation tests now call it directly instead of reading the page;
the D-02 no-floor rule and D-14 (no financial figures) are pinned
there and by the figures' absence from the public page. Coverage
tests pin the public variant: no member/ward figures, tracker
public-display gate respected, strength from the five public record
types (stories, initiatives, promises, projects, opportunities).
"""
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from campaigns.models import Campaign
from core.models import CommunityInitiative, ImpactStory, Opportunity
from donations.models import Donation
from intelligence.models import ArticleLocation, Project
from leadership.models import LGA, Ward, Zone
from staff.models import User, YouthProgram
from story_intelligence.models import Institution, Promise, StoryProfile


def make_geo(name='Jega', ward_name='Jega Ward'):
    zone, _ = Zone.objects.get_or_create(name='Test Zone')
    lga, _ = LGA.objects.get_or_create(name=name, zone=zone)
    ward, _ = Ward.objects.get_or_create(name=ward_name, lga=lga)
    return zone, lga, ward


def make_member(username, lga=None, ward=None, status='VERIFIED'):
    return User.objects.create_user(
        username=username, phone=username, role='GENERAL',
        status=status, lga=lga, ward=ward,
        first_name='Synthetic', last_name='Memberperson')


def make_article(title, **kw):
    author, _ = User.objects.get_or_create(
        username='p5_author',
        defaults={'phone': 'p5_author', 'role': 'GENERAL',
                  'status': 'PENDING'})
    kw.setdefault('slug', title.lower().replace(' ', '-'))
    kw.setdefault('content', 'Body text.')
    kw.setdefault('status', 'PUBLISHED')
    kw.setdefault('published_at', timezone.now())
    kw.setdefault('author', author)
    return Campaign.objects.create(title=title, **kw)


def metrics_by_key():
    # §59: the registry is internal now; compute it directly.
    from core.metrics import metric_groups
    found = {}
    for group in metric_groups():
        for metric in group['metrics']:
            found[metric['key']] = metric
    return found


class CommunitiesReachedFloorTests(TestCase):
    """D-02: no floor — the figure is the true recorded sum."""

    def test_small_sum_is_shown_as_recorded_not_floored(self):
        ImpactStory.objects.create(
            title='Small recorded reach', category='PROJECT',
            description='Synthetic.', communities_reached=3,
            people_impacted=10, is_published=True)
        from core.metrics import headline_figures
        self.assertEqual(headline_figures()['communities_reached'], 3)
        response = self.client.get(reverse('core:impact'))
        self.assertNotIn('communities_reached', response.context)
        metric = metrics_by_key()['communities_reached']
        self.assertEqual(metric['value'], 3)
        self.assertTrue(metric['recorded'])

    def test_no_stories_means_not_recorded_never_fifty(self):
        from core.metrics import headline_figures
        self.assertEqual(headline_figures()['communities_reached'], 0)
        metric = metrics_by_key()['communities_reached']
        self.assertFalse(metric['recorded'])
        self.assertIsNone(metric['value'])
        # §59: no measurement cards (or honest-gap cards) on the page.
        response = self.client.get(reverse('core:impact'))
        self.assertNotContains(response, 'Not yet recorded')
        self.assertNotContains(response, 'Measurement')

    def test_unpublished_stories_do_not_count(self):
        ImpactStory.objects.create(
            title='Draft reach', category='PROJECT',
            description='Synthetic.', communities_reached=500,
            is_published=False)
        from core.metrics import headline_figures
        self.assertEqual(headline_figures()['communities_reached'], 0)

    def test_home_figures_have_no_floor(self):
        # §32: A-13 (Stage 3A) removed the home figures calculation, so
        # the home view no longer exposes network_figures in any form —
        # there is no floored (or unfloored) home figure left to read.
        # The no-floor rule itself is still pinned where figures are
        # actually computed: the Impact page tests in this class.
        ImpactStory.objects.create(
            title='Home reach', category='PROJECT',
            description='Synthetic.', communities_reached=7,
            is_published=True)
        response = self.client.get(reverse('core:home'))
        self.assertNotIn('network_figures', response.context)


class MetricRegistryTests(TestCase):
    def setUp(self):
        _, self.lga, self.ward = make_geo()
        make_member('p5_member_a', lga=self.lga, ward=self.ward)
        make_member('p5_member_b', lga=self.lga, ward=self.ward)
        make_member('p5_pending', lga=self.lga, ward=self.ward,
                    status='PENDING')
        self.article = make_article(
            'Verified Civic Story', category='CIVIC',
            verification_status='VERIFIED')
        StoryProfile.objects.create(article=self.article, kind='IMPACT')
        CommunityInitiative.objects.create(
            title='Synthetic Initiative', category='PROJECT',
            status='ACTIVE', description='Synthetic.',
            location_text='Synthetic place', lga=self.lga,
            people_reached=40)
        YouthProgram.objects.create(
            title='Synthetic Training', description='Synthetic.',
            program_type='TRAINING', status='COMPLETED')
        Opportunity.objects.create(
            title='Synthetic Opportunity', slug='synthetic-opportunity',
            provider='Synthetic Provider',
            category='TRAINING', description='Synthetic.',
            application_link='https://example.org/apply',
            deadline='2027-06-01', status='OPEN')

    def test_six_groups_in_brief_order(self):
        # §59: groups are internal-only; the public page has none.
        from core.metrics import metric_groups
        names = [g['name'] for g in metric_groups()]
        response = self.client.get(reverse('core:impact'))
        self.assertNotIn('metric_groups', response.context)
        self.assertNotContains(response, 'Measurement')
        self.assertNotContains(response, 'kpn-metric-card')
        self.assertEqual(names, [
            'Network Reach', 'Community Development',
            'Media & Information', 'Youth Empowerment',
            'Civic Engagement', 'Organizational Performance'])

    def test_figures_trace_to_records(self):
        metrics = metrics_by_key()
        self.assertEqual(metrics['verified_members']['value'], 2)
        self.assertEqual(metrics['active_lgas']['value'], 1)
        self.assertEqual(metrics['active_lgas']['suffix'], ' of 21')
        self.assertEqual(metrics['active_wards']['value'], 1)
        self.assertEqual(metrics['active_wards']['suffix'], ' of 225')
        self.assertEqual(metrics['initiatives']['value'], 1)
        self.assertEqual(metrics['beneficiaries']['value'], 40)
        self.assertEqual(metrics['reports_published']['value'], 1)
        self.assertEqual(metrics['community_stories']['value'], 1)
        self.assertEqual(metrics['verified_reports']['value'], 1)
        self.assertEqual(metrics['civic_education']['value'], 1)
        self.assertEqual(metrics['training']['value'], 1)
        self.assertEqual(metrics['opportunity_programmes']['value'], 1)
        self.assertEqual(metrics['programmes_completed']['value'], 1)

    def test_every_recorded_metric_carries_provenance(self):
        from core.metrics import metric_groups
        for group in metric_groups():
            for metric in group['metrics']:
                self.assertTrue(metric['definition'], metric['key'])
                self.assertTrue(metric['source'], metric['key'])
                if metric['recorded']:
                    self.assertTrue(metric['period'], metric['key'])
                    self.assertIsNotNone(
                        metric['last_updated'], metric['key'])

    def test_provenance_is_rendered_beside_figures(self):
        # §59: provenance cards are gone from the public page; the
        # internal registry still carries definition + source (see
        # test_every_recorded_metric_carries_provenance).
        response = self.client.get(reverse('core:impact'))
        self.assertNotContains(response, 'Reporting period')
        self.assertNotContains(
            response, 'Members whose KPN registration has been verified.')
        self.assertNotContains(response, 'KPN member register')
        self.assertNotContains(response, 'verified member')

    def test_unrecorded_metrics_show_honest_state(self):
        metrics = metrics_by_key()
        # No mentorship programmes, no observer records, no promises.
        self.assertFalse(metrics['mentorship']['recorded'])
        self.assertFalse(metrics['observer_participation']['recorded'])
        self.assertFalse(metrics['commitments_tracked']['recorded'])
        self.assertIsNone(metrics['mentorship']['value'])

    def test_brief_headline_figures_never_appear(self):
        response = self.client.get(reverse('core:impact'))
        self.assertNotContains(response, '327+')
        self.assertNotContains(response, '93 / 225')
        self.assertNotContains(response, '20 / 21')

    def test_financial_figures_are_not_published(self):
        Donation.objects.create(
            donor_name='Synthetic Donor', amount='987654.00',
            reference='P5-TEST-REF', status='VERIFIED')
        response = self.client.get(reverse('core:impact'))
        self.assertNotContains(response, '987654')
        self.assertNotContains(response, 'Synthetic Donor')
        metric = metrics_by_key()['financial_transparency']
        self.assertFalse(metric['recorded'])
        self.assertNotContains(
            response, 'published where approved for publication')


class CoverageMapTests(TestCase):
    def setUp(self):
        _, self.jega, self.jega_ward = make_geo('Jega', 'Jega Ward')
        _, self.zuru, _ = make_geo('Zuru', 'Zuru Ward')
        make_member('p5_cov_a', lga=self.jega, ward=self.jega_ward)
        self.article = make_article('Jega Market Story')
        ArticleLocation.objects.create(
            article=self.article, lga=self.jega, kind='MANUAL')
        CommunityInitiative.objects.create(
            title='Jega Initiative', category='PROJECT', status='ACTIVE',
            description='Synthetic.', location_text='Jega',
            lga=self.jega, people_reached=5)
        institution = Institution.objects.create(
            name='Synthetic Institution', kind='AGENCY')
        Promise.objects.create(
            institution=institution, title='Jega Promise',
            description='Synthetic.', announced_on=timezone.localdate(),
            lga=self.jega, status='ANNOUNCED')
        Project.objects.create(
            title='Jega Project', description='Synthetic.',
            category='ROAD', lga=self.jega, status='IN_PROGRESS')

    def rows_by_name(self, response):
        return {row['lga'].name: row
                for row in response.context['coverage_rows']}

    def test_coverage_counts_from_records(self):
        response = self.client.get(reverse('core:impact'))
        rows = self.rows_by_name(response)
        jega = rows['Jega']
        # §60: per-LGA member count is public on the card; the
        # platform total is not stated (see §60 tests).
        self.assertEqual(jega['members'], 1)
        self.assertIsNone(jega['wards_active'])
        self.assertEqual(jega['stories'], 1)
        self.assertEqual(jega['initiatives'], 1)
        # Fixture promise/project are not public_display=APPROVED,
        # so the public count is 0 (§41 gate).
        self.assertEqual(jega['promises'], 0)
        self.assertEqual(jega['projects'], 0)
        self.assertEqual(jega['opportunities'], 0)
        self.assertEqual(jega['strength'], 2)
        self.assertTrue(jega['covered'])
        self.assertEqual(jega['fill'], '#93d3a4')

    def test_uncovered_lga_is_shown_as_not_covered(self):
        response = self.client.get(reverse('core:impact'))
        rows = self.rows_by_name(response)
        zuru = rows['Zuru']
        self.assertEqual(zuru['strength'], 0)
        self.assertFalse(zuru['covered'])
        self.assertEqual(zuru['fill'], '#e9f0ea')
        self.assertContains(response, 'Not yet covered')
        totals = response.context['coverage_totals']
        self.assertEqual(totals['lgas_covered'], 1)
        self.assertEqual(totals['lgas_total'], 2)

    def test_map_renders_real_boundaries_and_attribution(self):
        response = self.client.get(reverse('core:impact'))
        # The Jega path from the validated COD-AB geometry.
        self.assertContains(response, 'M392.8,398.8L372.8,402.6')
        self.assertContains(response, 'COD-AB')
        self.assertContains(response, 'Humanitarian Data Exchange')

    def test_map_renders_at_all_widths(self):
        # Owner correction 2026-11-24: the coverage map shows on
        # mobile too — no desktop-only wrapper in the markup, the
        # SVG is rendered, the LGA list stays below it, and the old
        # under-900px hiding rule is gone from the design CSS.
        from pathlib import Path

        from django.conf import settings

        response = self.client.get(reverse('core:impact'))
        self.assertContains(response, 'kpn-cov-svg')
        self.assertContains(response, 'kpn-cov-mapwrap')
        self.assertNotContains(response, 'kpn-cov-desktop')
        self.assertContains(response, 'kpn-cov-list')
        css = (Path(settings.BASE_DIR)
               / 'static/staff/css/kpn-design.css').read_text()
        self.assertNotIn('kpn-cov-desktop', css)
        self.assertNotIn('.kpn-cov-desktop { display:none', css)

    def test_draft_stories_do_not_count_as_coverage(self):
        draft = make_article('Unpublished Jega Draft', status='DRAFT',
                             published_at=None)
        ArticleLocation.objects.create(
            article=draft, lga=self.zuru, kind='MANUAL')
        response = self.client.get(reverse('core:impact'))
        rows = self.rows_by_name(response)
        self.assertEqual(rows['Zuru']['stories'], 0)
        self.assertFalse(rows['Zuru']['covered'])

    def test_selected_lga_panel(self):
        response = self.client.get(
            reverse('core:impact'), {'lga': self.jega.pk})
        self.assertEqual(
            response.context['coverage_selected']['lga'], self.jega)
        self.assertContains(response, '2 of 5 record types present')
        self.assertContains(response, 'Read Jega news')

    def test_invalid_lga_param_falls_back_to_statewide(self):
        response = self.client.get(
            reverse('core:impact'), {'lga': 'not-a-number'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['coverage_selected'])

    def test_no_member_names_leak(self):
        response = self.client.get(reverse('core:impact'))
        self.assertNotContains(response, 'Memberperson')
        self.assertNotContains(response, 'p5_cov_a')

    def test_hero_is_real_kebbi_photo_no_credit(self):
        response = self.client.get(reverse('core:impact'))
        self.assertContains(response, 'metrics-hero')
        # Owner instruction 2026-11-24: hero credit lines removed site-wide.
        self.assertNotContains(
            response,
            'Yauri Rigata, Kebbi State — Photo: Rex Clarke Adventures')
        self.assertNotContains(response, 'kpn-hero-credit')
        # §32 D-04 sweep: the planning-style "To show…" hero purpose
        # statement was replaced with reader-facing copy.
        # §59 hero copy: map + LGA listing only.
        self.assertContains(
            response,
            'Where KPN work is recorded across Kebbi State')
