"""Stage 4 — D-01/D-02 shared tokens and the three D-03/D-05 samples.

Pins: the exact D-01 token values in the shared stylesheet (light and
dark), base elements referencing the tokens, the D-02 scales/stacks,
the shipped serif cmap behaviour (Source Serif 4 Latin coverage; Hausa
hooked letters absent from Source Serif 4 and present in the shipped
Noto Serif fallback), and the three sample screens (Home, article
detail, LGA Network Lead workspace).
"""
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from fontTools.ttLib import TTFont

from campaigns.models import Campaign
from core.models import CommunityReport, Opportunity
from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import User
from telegram_integration.models import TelegramMembership

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

CSS = (Path(settings.BASE_DIR) / 'static' / 'staff' / 'css'
       / 'kpn-design.css').read_text()
FONTS = Path(settings.BASE_DIR) / 'static' / 'fonts'
HAUSA = [0x0253, 0x0257, 0x0199, 0x01B4, 0x0181, 0x018A, 0x0198, 0x01B3]


class TokenTests(TestCase):
    def test_light_tokens_exact(self):
        for token in ('--kpn-bg:#f6f8f6', '--kpn-surface:#ffffff',
                      '--kpn-text:#17251c', '--kpn-quiet:#57635b',
                      '--kpn-border:#dce3de', '--kpn-primary:#176b36',
                      '--kpn-on-primary:#ffffff',
                      '--kpn-warning-text:#7a5200',
                      '--kpn-error-text:#a32020'):
            self.assertIn(token, CSS)

    def test_dark_tokens_exact(self):
        for token in ('--kpn-bg:#121a15', '--kpn-surface:#19221c',
                      '--kpn-text:#e6ebe7', '--kpn-quiet:#bac6bd',
                      '--kpn-border:#3b483e', '--kpn-primary:#7fd39a',
                      '--kpn-on-primary:#0b2415',
                      '--kpn-warning-text:#f5c451',
                      '--kpn-error-text:#ff9d9d'):
            self.assertIn(token, CSS)

    def test_base_elements_reference_tokens(self):
        self.assertIn('body{background:var(--kpn-bg);color:var(--kpn-text)',
                      CSS)
        self.assertIn('a{color:var(--kpn-primary)}', CSS)
        self.assertIn(':focus-visible{outline:3px solid var(--kpn-focus)',
                      CSS)
        self.assertIn('.kpn-btn-primary{background:var(--kpn-primary);'
                      'color:var(--kpn-on-primary)', CSS)

    def test_d02_scales_and_stacks(self):
        for token in ('--kpn-fs-13:13px', '--kpn-fs-14:14px',
                      '--kpn-fs-16:16px', '--kpn-fs-20:20px',
                      '--kpn-fs-28:28px', '--kpn-fs-40:40px',
                      '--kpn-space-1:4px', '--kpn-space-8:64px',
                      '--kpn-radius-control:6px', '--kpn-radius-card:8px',
                      '--kpn-control-height:44px', '--kpn-reading-width:70ch'):
            self.assertIn(token, CSS)
        self.assertIn('"Source Serif 4","Noto Serif"', CSS)
        self.assertIn('source-serif-4-600.woff2', CSS)
        self.assertIn('source-serif-4-700.woff2', CSS)


class FontCoverageTests(TestCase):
    def test_serif_latin_and_fallback_coverage(self):
        for weight in (600, 700):
            font = TTFont(FONTS / f'source-serif-4-{weight}.woff2')
            cmap = font.getBestCmap()
            self.assertEqual(font['OS/2'].usWeightClass, weight)
            for cp in (0x41, 0x61, 0xE0, 0x1EB9):  # Latin + Latin Extended
                self.assertIn(cp, cmap)
            # Documented gap: Source Serif 4 carries none of the Hausa
            # hooked letters; the stack's Noto Serif fallback does.
            for cp in HAUSA:
                self.assertNotIn(cp, cmap)
        noto = TTFont(FONTS / 'NotoSerif-Regular.ttf').getBestCmap()
        for cp in HAUSA:
            self.assertIn(cp, noto)

    def test_font_licences_present(self):
        self.assertTrue((FONTS / 'OFL-SourceSerif4.txt').exists())
        self.assertTrue((FONTS / 'inter' / 'OFL.txt').exists())


@override_settings(STORAGES=STORAGES)
class HomeSampleTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(
            username='s4_author', phone='s4_author', status='VERIFIED')

    def test_home_with_items(self):
        Campaign.objects.create(
            title='Sample Story One', slug='sample-story-one',
            author=self.author, status='PUBLISHED',
            published_at=timezone.now(), content='Body text.')
        Opportunity.objects.create(
            title='Sample Opportunity', slug='sample-opportunity',
            provider='Sample Provider', status='OPEN')
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        # §38d (owner, 2 Dec 2026): the D-03 sample photo hero is
        # superseded on the Home page by the restored green-blue
        # gradient header band — no photograph. The sections below
        # the hero keep the sample layout asserted by this class.
        self.assertContains(response, 'kpn-home-hero-band')
        self.assertNotContains(response, 'kpn-sample-hero')
        self.assertNotContains(response, "img/home-hero.jpg")
        self.assertContains(response, 'Sample Story One')
        self.assertContains(response, 'Sample Opportunity')
        self.assertContains(response, 'One Voice, One Change.')

    def test_home_empty_sections_show_next_step(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No stories published yet')
        self.assertContains(response, 'No current opportunities listed')
        self.assertContains(response, 'Report a need in your area')


@override_settings(STORAGES=STORAGES)
class ArticleSampleTests(TestCase):
    def test_article_detail_layout(self):
        author = User.objects.create_user(
            username='s4_writer', phone='s4_writer', status='VERIFIED')
        zone = Zone.objects.create(name='Kebbi Central')
        lga = LGA.objects.create(name='Birnin Kebbi', zone=zone)
        article = Campaign.objects.create(
            title='Detail Sample', slug='detail-sample', author=author,
            status='PUBLISHED', published_at=timezone.now(),
            subheadline='A short summary.', content='Readable body text.',
            lga=lga, location='Birnin Kebbi',
            verification_status='VERIFIED',
            source_name='Sample Source', source_url='https://example.org/s')
        response = self.client.get(f'/newsroom/{article.slug}/')
        if response.status_code == 404:
            from django.urls import reverse
            response = self.client.get(
                reverse('campaigns:article_detail', args=[article.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'kpn-article')
        self.assertContains(response, 'A short summary.')
        self.assertContains(response, 'KPN Verified')
        self.assertContains(response, 'Birnin Kebbi')
        self.assertContains(response, 'Sources')
        self.assertContains(response, '/corrections/')


@override_settings(STORAGES=STORAGES)
class LgaWorkspaceSampleTests(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name='Kebbi Central')
        self.lga = LGA.objects.create(name='Birnin Kebbi', zone=self.zone)
        self.ward = Ward.objects.create(name='Nassarawa Ward', lga=self.lga)
        rd = RoleDefinition.objects.create(
            title='LGA Network Lead', tier='LGA', seat_number=931)
        self.lead = User.objects.create_user(
            username='s4_lead', phone='s4_lead', status='VERIFIED',
            role='LGA', role_definition=rd, zone=self.zone, lga=self.lga)
        TelegramMembership.objects.create(
            user=self.lead, telegram_user_id=999300001, is_verified=True,
            telegram_status='member')
        CommunityReport.objects.create(
            reporter_name='Sample Reporter', location_details='Somewhere',
            status='PENDING', lga=self.lga, ward=self.ward)

    def test_workspace_first_screen(self):
        # §33 (owner ruling, 2 Dec 2026): the owner REJECTED this D-05
        # sample workspace design, so the route no longer renders it.
        # This test now pins the restored legacy dashboard instead: the
        # canonical role header, profile-first legacy sections, and no
        # trace of the workspace shell. The sample template remains in
        # the tree unused (lga_coordinator_d05_sample.html).
        self.client.force_login(self.lead)
        response = self.client.get('/account/dashboards/lga-coordinator/')
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('LGA Network Lead Dashboard', content)
        self.assertIn('My Statistics', content)
        self.assertIn('My Responsibilities', content)
        self.assertIn('Recent Activity (Community News)', content)
        # The rejected workspace layout is gone from the live route.
        self.assertNotIn('kpn-ws-', content)
        self.assertNotIn('KPN Staff Workspace', content)
        self.assertNotIn('Needs your action', content)
