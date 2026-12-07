"""§40 Community Voice page — one card per voice, description closed
behind a Read control (owner, 6 Dec 2026).

Pins: the rebuilt feed card (card image first, "View real post"
button, body + context inside the collapsed x-show block), the
report card's collapsed description, the civic subnav no longer
linking to Community Voice, and the Community page still linking to
the voice page.
"""
import base64

from django.core.files.base import ContentFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import CommunityReport, CommunityVoicePost
from editorial.tests.helpers import geo

PNG_1PX = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8'
    'Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=')


class CommunityVoiceCardTests(TestCase):
    def setUp(self):
        self.zone, self.lga, self.ward = geo()
        self.post = CommunityVoicePost.objects.create(
            title='Voice: the borehole is fixed',
            body='Unique voice body about the borehole.',
            context='Unique voice context from the visit.',
            attribution='Aisha Bello (@aishabello)',
            platform='FACEBOOK',
            source_url='https://facebook.com/example/posts/7',
            category='INFRASTRUCTURE',
            lga=self.lga, ward=self.ward,
            status='PUBLISHED', published_at=timezone.now())
        self.post.card_image.save(
            's40-card.png', ContentFile(PNG_1PX), save=True)
        self.report = CommunityReport.objects.create(
            reporter_name='Private Person', reporter_phone='08000000000',
            lga=self.lga, ward=self.ward, zone=self.zone,
            location_details='Near the market', category='HEALTH',
            what_happened='Unique concern text about the clinic roof.',
            why_is_it_important='Patients get wet when it rains.',
            status='APPROVED', info_status='CONFIRMED',
            published_to_voice=True, voice_published_at=timezone.now())

    def test_page_renders_cards_with_read_controls(self):
        response = self.client.get(reverse('core:community_voice'))
        self.assertEqual(response.status_code, 200, response.content)
        html = response.content.decode()
        self.assertContains(response, 'View real post')
        self.assertContains(response, 'Community Voice · Community · KPN')
        # The editorial post's body sits inside its collapsed block:
        # after the post title, the x-show marker comes before the body.
        rest = html[html.find(self.post.title):]
        marker = rest.find('x-show="open"')
        self.assertGreater(marker, -1)
        collapsed = rest[marker:]
        self.assertIn('Unique voice body about the borehole.', collapsed)
        self.assertIn('Unique voice context from the visit.', collapsed)
        self.assertNotIn(
            'Unique voice body about the borehole.', rest[:marker])
        # The report's description is collapsed the same way, and a
        # report card carries no "View real post" button of its own:
        # exactly one such button on the page (the editorial post's).
        self.assertEqual(html.count('View real post'), 1)
        report_rest = html[html.find('Unique concern text'):]
        self.assertIn('Patients get wet when it rains.', report_rest)

    def test_civic_subnav_has_no_community_voice_link(self):
        response = self.client.get(reverse('core:civic_education'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        # Scope the check to the subnav itself: the site-wide nav now
        # links Community Voice from the Community menu on every page.
        subnav = html.split('kpn-civic-subnav', 1)[1].split('</nav>', 1)[0]
        self.assertNotIn('community-voice', subnav)
        self.assertNotIn('Community Voice', subnav)

    def test_community_page_still_links_to_voice_page(self):
        response = self.client.get(reverse('core:community'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '/civic/community-voice/')
        self.assertContains(response, 'Read Community Voice')
