"""Audit Stage 3 tests: W-07 journeys, A-04, A-05, A-06, A-09, A-11,
A-13, A-14, A-16, A-17.

Note (A-05): keyboard-menu behaviour is asserted at template/JS level
(attributes and handler code present in the rendered base template);
full browser testing is Not tested.
"""
import pathlib

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from campaigns.models import Campaign
from core.models import CommunityReport
from editorial.tests.helpers import general_member, geo, make_user
from intelligence.models import Project
from media.models import MediaItem
from staff.models import User

CSS = (pathlib.Path(__file__).resolve().parents[2]
       / 'static/staff/css/kpn-design.css').read_text()


def make_article(title, slug, **kw):
    author = kw.pop('author', None) or make_user(f'auth_{slug}')
    kw.setdefault('status', 'PUBLISHED')
    kw.setdefault('published_at', timezone.now())
    kw.setdefault('content', 'Body text.')
    return Campaign.objects.create(
        title=title, slug=slug, author=author, **kw)


class W07JourneyTests(TestCase):
    def test_about_next_steps_and_facts(self):
        r = self.client.get(reverse('core:about'))
        self.assertContains(r, 'Next steps')
        self.assertContains(r, reverse('core:leadership'))
        self.assertContains(r, reverse('staff:register'))
        self.assertContains(r, reverse('core:contact'))
        self.assertContains(r, '30 May 2023')
        self.assertContains(r, 'Incorporated Trustees')

    def test_patrons_next_step(self):
        r = self.client.get(reverse('core:patrons'))
        self.assertContains(r, 'Next steps')
        self.assertContains(r, reverse('core:leadership'))

    def test_join_page_has_no_note(self):
        # §62 owner correction: registration page carries no note at all.
        r = self.client.get(reverse('staff:register'))
        self.assertNotContains(r, 'Please note')
        self.assertNotContains(r, 'leadership applications only')
        self.assertNotContains(r, 'Joining as a General Member?')

    def test_advocacy_raise_a_concern(self):
        r = self.client.get(reverse('core:advocacy'))
        self.assertContains(r, 'Raise a concern')
        self.assertContains(r, reverse('core:community_report'))

    def test_gallery_linked_from_footer_and_community(self):
        r = self.client.get(reverse('core:home'))
        self.assertContains(r, reverse('core:gallery'))
        r = self.client.get(reverse('core:community'))
        self.assertContains(r, reverse('core:gallery'))


class W07CommunityReportReferenceTests(TestCase):
    def setUp(self):
        cache.clear()

    def _payload(self):
        zone, lga, ward = geo()
        return {
            'reporter_name': 'Public Reporter',
            'reporter_phone': '08031112222',
            'category': 'INFRASTRUCTURE',
            'lga': str(lga.pk), 'ward': str(ward.pk),
            'location_details': 'By the old market',
            'incident_date': str(timezone.localdate()),
            'what_happened': 'The public tap has been dry for weeks.',
            'who_was_involved': '', 'why_is_it_important': '',
        }

    def test_reference_saved_and_shown_without_response_time_promise(self):
        r = self.client.post(reverse('core:community_report'),
                             self._payload(), follow=True)
        report = CommunityReport.objects.get()
        self.assertTrue(report.reference)
        self.assertTrue(report.reference.startswith('KPN-CR-'))
        self.assertContains(r, report.reference)
        self.assertContains(r, 'reviewed by the KPN team')
        self.assertNotContains(r, 'within 24 hours')
        self.assertNotContains(r, 'within 48 hours')

    def test_references_are_unique(self):
        a = CommunityReport(reporter_name='A', location_details='X',
                            category='HEALTH', what_happened='Y')
        a.save()
        b = CommunityReport(reporter_name='B', location_details='X',
                            category='HEALTH', what_happened='Y')
        b.save()
        self.assertNotEqual(a.reference, b.reference)


class ReportStoryEligibilityTests(TestCase):
    def test_ineligible_member_sees_explanation_not_home_redirect(self):
        user = general_member('stage3_member')
        self.client.force_login(user)
        r = self.client.get(reverse('core:report_a_story'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Only KPN Trusted Reporters and Leaders')

    def test_home_hides_report_story_link_from_ineligible(self):
        user = general_member('stage3_member2')
        self.client.force_login(user)
        r = self.client.get(reverse('core:home'))
        self.assertNotContains(r, reverse('core:report_a_story'))

    def test_trusted_reporter_sees_link_and_form(self):
        user = make_user('stage3_trusted', role='GENERAL')
        user.is_trusted_reporter = True
        user.save()
        self.client.force_login(user)
        r = self.client.get(reverse('core:home'))
        self.assertContains(r, reverse('core:report_a_story'))
        r = self.client.get(reverse('core:report_a_story'))
        self.assertEqual(r.status_code, 200)


class A04ElectionFindingTests(TestCase):
    def test_unlabelled_election_titled_article_absent(self):
        make_article('Election Day Arrives', 'election-day-arrives')
        r = self.client.get(reverse('core:election_observation'))
        self.assertNotContains(r, 'Election Day Arrives')
        self.assertContains(r, 'No observation findings have been published yet')

    def test_labelled_article_appears(self):
        make_article('Ward Count Finding', 'ward-count-finding',
                     is_election_finding=True)
        r = self.client.get(reverse('core:election_observation'))
        self.assertContains(r, 'Ward Count Finding')

    def test_no_trained_observer_coverage_claim(self):
        r = self.client.get(reverse('core:election_observation'))
        self.assertNotContains(r, 'trained observers monitor polling units across Kebbi State')


class A05KeyboardMenuTests(TestCase):
    def test_dropdown_toggles_keyboard_and_aria(self):
        r = self.client.get(reverse('core:home'))
        html = r.content.decode()
        self.assertEqual(html.count(':aria-expanded="open"'), 4)
        self.assertIn('@click="open = !open"', html)
        self.assertIn('@keydown.enter.prevent="open = !open"', html)
        self.assertIn('@keydown.space.prevent="open = !open"', html)
        self.assertIn('@keydown.escape="open = false"', html)
        self.assertIn('@focusout=', html)
        self.assertIn('aria-haspopup="true"', html)


class A06ContrastAndLabelTests(TestCase):
    def test_css_values(self):
        self.assertIn('#7fd39a', CSS)
        self.assertIn('.dark .kpn-breadcrumb a { color:#7fd39a; }', CSS)
        self.assertIn('#57635b', CSS)
        self.assertIn('#bac6bd', CSS)
        self.assertIn('.kpn-structure-tile.green { background:#176b36; }', CSS)
        self.assertIn('--kpn-gold-dark:   #7a5203', CSS)
        self.assertNotIn('--kpn-gold-dark:   #a8740a', CSS)

    def test_contact_fields_labelled(self):
        r = self.client.get(reverse('core:contact'))
        self.assertContains(r, 'for="contact-name"')
        self.assertContains(r, 'id="contact-name"')
        self.assertContains(r, 'for="contact-email"')
        self.assertContains(r, 'for="contact-message"')

    def test_faq_search_labelled(self):
        r = self.client.get(reverse('core:faq'))
        self.assertContains(r, 'for="faqSearch"')
        self.assertContains(r, 'aria-label="Search FAQs"')

    def test_filter_fields_labelled(self):
        r = self.client.get(reverse('core:leadership'))
        self.assertContains(r, 'for="zoneSelect"')
        self.assertContains(r, 'for="lgaSelect"')
        self.assertContains(r, 'for="wardSelect"')
        # §59 (owner, 13 Dec 2026): category/Types filter only —
        # page search bars and other filters removed everywhere.
        r = self.client.get(reverse('core:opportunities'))
        self.assertNotContains(r, 'aria-label="Search opportunities"')
        self.assertContains(r, 'aria-label="Filter by category"')
        self.assertNotContains(r, 'aria-label="Filter by status"')
        self.assertNotContains(r, 'aria-label="Filter by LGA"')
        r = self.client.get(reverse('core:community'))
        self.assertNotContains(r, 'aria-label="Search initiatives"')
        self.assertContains(r, 'aria-label="Filter by type"')
        self.assertNotContains(r, 'aria-label="Filter by stage"')
        self.assertNotContains(r, 'aria-label="Filter by LGA"')
        r = self.client.get(reverse('campaigns:newsroom'))
        self.assertNotContains(r, 'aria-label="Search articles"')
        self.assertContains(r, 'aria-label="Filter by category"')


class A09ArticleSharingTagTests(TestCase):
    def test_article_head_has_description_and_og(self):
        make_article('Tagged Story', 'tagged-story',
                     meta_description='A tagged description.')
        r = self.client.get(reverse('campaigns:article_detail',
                                    kwargs={'slug': 'tagged-story'}))
        self.assertContains(r, 'A tagged description.')
        self.assertContains(r, 'property="og:title"')
        self.assertContains(r, 'property="og:description"')


class A11PaginationAndBadFilterTests(TestCase):
    def test_newsroom_page_two(self):
        author = make_user('stage3_news_author')
        for i in range(14):
            make_article(f'News Item {i}', f'news-item-{i}', author=author)
        r = self.client.get(reverse('campaigns:newsroom') + '?page=2')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Page 2 of 2')

    def test_gallery_page_two(self):
        uploader = make_user('stage3_uploader')
        for i in range(13):
            MediaItem.objects.create(
                title=f'Photo {i}', media_type='PHOTO', status='APPROVED',
                uploaded_by=uploader, file='gallery/x.jpg')
        r = self.client.get(reverse('core:gallery') + '?page=2')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Page 2 of 2')

    def test_project_register_page_two(self):
        for i in range(13):
            # §41: public list shows Approved records only.
            Project.objects.create(title=f'Project {i}', project_code=f'KPN-PRJ-{i:03d}',
                                   public_display='APPROVED')
        r = self.client.get(reverse('projects:list') + '?page=2')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Page 2 of 2')

    def test_bad_filters_return_200(self):
        urls = [
            reverse('core:leadership') + '?zone=abc',
            reverse('core:leadership') + '?lga=xyz&ward=!!',
            reverse('core:leadership') + '?zone=99999',
            reverse('campaigns:newsroom') + '?lga=abc',
            reverse('campaigns:newsroom') + '?date_from=bad&date_to=nope',
            reverse('core:opportunities') + '?lga=abc',
            reverse('core:community') + '?lga=abc',
            reverse('projects:list') + '?lga=abc',
        ]
        for url in urls:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)


class A13LinkLabelHeadingTests(TestCase):
    def test_home_advocacy_cards_link_to_detail(self):
        from core.models import AdvocacyCampaign
        c = AdvocacyCampaign.objects.create(
            title='Clean Water Campaign', issue='Water access.',
            background='Background.', status='ACTIVE', is_active=True)
        r = self.client.get(reverse('core:home'))
        self.assertContains(
            r, reverse('core:advocacy_detail', kwargs={'pk': c.pk}))

    def test_home_view_has_no_network_figures(self):
        r = self.client.get(reverse('core:home'))
        self.assertNotIn('network_figures', r.context)

    def test_menu_labels_unified(self):
        r = self.client.get(reverse('core:home'))
        html = r.content.decode()
        self.assertNotIn('Volunteer Network', html)
        # §60: removed from Community menu; Join Us remains.
        self.assertNotIn('Leadership Application', html)
        self.assertIn('Join Us', html)
        self.assertIn('Civic Engagement &amp; Advocacy', html)
        # Menu labels only (page body copy may legitimately differ):
        self.assertNotIn('>About KPN\n', html)
        self.assertNotIn('>About Us</a>', html)

    def test_article_share_links_have_names(self):
        make_article('Share Story', 'share-story')
        r = self.client.get(reverse('campaigns:article_detail',
                                    kwargs={'slug': 'share-story'}))
        self.assertContains(r, 'aria-label="Share on Facebook"')
        self.assertContains(r, 'aria-label="Share on X"')
        self.assertContains(r, 'aria-label="Share on WhatsApp"')

    def test_gallery_lightbox_keyboard(self):
        uploader = make_user('stage3_uploader2')
        MediaItem.objects.create(
            title='Keyboard Photo', media_type='PHOTO', status='APPROVED',
            uploaded_by=uploader, file='gallery/x.jpg')
        r = self.client.get(reverse('core:gallery'))
        self.assertContains(r, 'data-lightbox-src=')
        self.assertContains(r, 'aria-label="Enlarge photo: Keyboard Photo"')
        self.assertContains(r, 'ArrowRight')
        self.assertContains(r, 'aria-label="Close photo viewer"')


class A14FaqAndConstitutionTests(TestCase):
    def test_faq_has_no_x_collapse_and_combines_filters(self):
        r = self.client.get(reverse('core:faq'))
        html = r.content.decode()
        self.assertNotIn('x-collapse', html)
        self.assertIn('matchesCategory && matchesSearch', html)

    def test_constitution_linked_from_faq_and_conduct(self):
        for url_name in ('core:faq', 'core:code_of_conduct'):
            r = self.client.get(reverse(url_name))
            self.assertContains(r, 'documents/kpn-constitution')

    def test_constitution_file_present_and_checksum(self):
        import hashlib
        src = pathlib.Path.home() / 'workspace/user/files/KPN_Constitution_2_132q.pdf'
        dst = (pathlib.Path(__file__).resolve().parents[2]
               / 'static/documents/kpn-constitution.pdf')
        self.assertTrue(dst.exists())
        self.assertEqual(hashlib.md5(src.read_bytes()).hexdigest(),
                         hashlib.md5(dst.read_bytes()).hexdigest())


class A16ImpactTests(TestCase):
    def test_impact_metrics_carry_source(self):
        # §59: measurement cards removed; the map keeps its boundary
        # source attribution.
        r = self.client.get(reverse('core:impact'))
        self.assertContains(r, 'Humanitarian Data Exchange')
        self.assertNotContains(r, 'real-time')
        self.assertNotContains(r, '0+ communities')


class A17SeoTests(TestCase):
    def test_robots(self):
        r = self.client.get('/robots.txt')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Disallow: /admin/')
        self.assertContains(r, 'Disallow: /account/')
        self.assertContains(r, 'Disallow: /editorial/')
        self.assertContains(r, 'Disallow: /api/')

    def test_sitemap_public_only(self):
        r = self.client.get('/sitemap.xml')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '/about/')
        self.assertNotContains(r, '/admin/')
        self.assertNotContains(r, '/account/')
        self.assertNotContains(r, '/editorial/')

    def test_public_page_canonical_description_favicon(self):
        r = self.client.get(reverse('core:about'))
        self.assertContains(r, 'rel="canonical"')
        self.assertContains(r, 'rel="icon"')
        self.assertContains(r, 'name="description"')
        self.assertContains(r, 'state-wide organisation')
