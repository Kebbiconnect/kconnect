"""§60 owner corrections (13 Dec 2026, circled screenshots).

1. Circled elements removed: civic sub-navigation pill row,
   Newsroom hero category pills, "Leadership Application" in the
   Community menu (desktop + mobile). Pages remain reachable via
   the main menu; Join Us still reaches registration; the §59
   Newsroom category filter remains the one category control.
2. Image attach failure root cause: long story titles slugified
   past featured_image's 100-char field; Cloudinary uploaded and
   returned a longer public_id, so the database save failed after
   upload. Short content-hash filename + max_length=500.
3. Impact LGA cards show per-LGA member counts again; the
   platform-wide total of active members is stated nowhere public.
"""
import base64
import io
import json
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from campaigns.models import Campaign
from editorial import publish, services
from editorial.models import Item
from editorial.tests.helpers import media_director
from leadership.models import LGA, Ward, Zone
from staff.models import User

TOKEN = 'section60-test-token'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}

# The exact held Future Signal title from the owner's screenshot:
# slugifies to 106 chars, so the old stored path was 120 chars.
LONG_TITLE = ("Kebbi's Campaign Argument Is Shifting From Promises "
              "to Proof, and Voters Are Being Asked to Check the Lists")


def image_b64(fmt='JPEG'):
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (64, 64), 'green').save(buffer, format=fmt)
    return base64.b64encode(buffer.getvalue()).decode()


class CircledElementsRemovedTests(TestCase):
    def test_civic_pages_have_no_subnav_pill_row(self):
        for name in ('core:civic', 'core:civic_education',
                     'core:civic_governance', 'core:advocacy',
                     'core:election_observation'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200, name)
            self.assertNotContains(response, 'kpn-civic-subnav')
        # No orphaned pages: the main menu still links them all.
        html = self.client.get(reverse('core:civic_education')) \
            .content.decode()
        for name in ('core:civic', 'core:civic_education',
                     'core:civic_governance', 'core:advocacy',
                     'core:election_observation'):
            self.assertIn(reverse(name), html)

    def test_newsroom_hero_has_no_category_pills_filter_remains(self):
        response = self.client.get(reverse('campaigns:newsroom'))
        self.assertNotContains(response, 'kpn-news-chips')
        self.assertNotContains(response, 'kpn-news-chip')
        # The one category control (§59) remains, Sports included.
        self.assertContains(response, 'aria-label="Filter by category"')
        self.assertContains(response, '>Sports</option>')

    def test_no_leadership_application_menu_item_join_us_remains(self):
        response = self.client.get(reverse('core:home'))
        self.assertNotContains(response, 'Leadership Application')
        # Leadership application remains reachable via Join Us.
        self.assertContains(response, 'Join Us')
        self.assertContains(response, reverse('staff:register'))


@override_settings(KPN_EDITORIAL_ENABLED=True,
                   KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class LongTitleImageAttachTests(TestCase):
    def setUp(self):
        self.director = media_director('s60_director')

    def _submit(self, draft, url):
        return self.client.post(
            reverse('editorial:brain_submit_item'),
            data=json.dumps({
                'kind': 'SIGNAL', 'title': draft['title'],
                'source_url': url, 'source_name': 'Example News',
                'text': 'Evidence text.', 'draft': draft}),
            content_type='application/json', **AUTH)

    def _draft(self):
        return {
            'title': LONG_TITLE,
            'body': ('Type: Analysis\nEvidence: lists are published.\n'
                     'Interpretation: argument is shifting.\n'
                     'What is unknown: voter response.\n'
                     'What to watch: campaign claims.'),
            'category': 'GENERAL',
            'signal_category': 'POLICY_GOVERNANCE',
            'signal_confidence': 'EMERGING',
            'signal_observation': 'Campaign language is shifting.',
            'image_base64': image_b64(),
        }

    @override_settings(MEDIA_ROOT='/tmp/kpn-test-media')
    def test_long_title_signal_publishes_with_short_image_name(self):
        response = self._submit(self._draft(),
                                'https://example.com/s60-signal')
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['published'],
                        response.json())
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertTrue(article.featured_image)
        # Stored path fits even the old 100-char column.
        self.assertLessEqual(len(article.featured_image.name), 100)
        self.assertIn('story-', article.featured_image.name)

    def test_featured_image_field_allows_cloudinary_public_ids(self):
        field = Campaign._meta.get_field('featured_image')
        self.assertEqual(field.max_length, 500)

    def test_cloudinary_style_suffix_still_fits(self):
        """Simulate Cloudinary: upload succeeds and returns a
        public_id with a unique suffix appended. With the short
        hash name the returned ID fits the column and the model
        save after upload succeeds (the §60 failure mode)."""
        article = Campaign.objects.create(
            author=self.director, title=LONG_TITLE,
            slug='s60-cloudinary-sim', content='Body.',
            status='PUBLISHED', published_at=timezone.now())
        storage = Campaign._meta.get_field('featured_image').storage

        def cloudinary_save(name, content, max_length=None):
            # Truncate like the real storage, then append the
            # unique-filename suffix Cloudinary adds.
            if max_length and len(name) > max_length:
                name = name[:max_length]
            return name.rsplit('.', 1)[0] + '_x7k2p9'

        with mock.patch.object(storage, 'save',
                               side_effect=cloudinary_save):
            publish._attach_image(
                article, {'image_base64': image_b64()})
        article.refresh_from_db()
        self.assertTrue(article.featured_image)
        self.assertLessEqual(
            len(article.featured_image.name),
            Campaign._meta.get_field('featured_image').max_length)

    def test_desk_error_is_plain_english_not_raw_code(self):
        item = Item.objects.create(
            key='s60-desk', kind='SIGNAL', title=LONG_TITLE,
            state='REVIEW', source_url='https://example.com/s60-desk',
            original={'title': LONG_TITLE, 'text': 'E',
                      'source_url': 'https://example.com/s60-desk'},
            draft=self._draft())
        storage = Campaign._meta.get_field('featured_image').storage
        with mock.patch.object(
                storage, 'save',
                side_effect=RuntimeError('storage unavailable')):
            with self.assertRaises(ValidationError) as ctx:
                services.act(self.director, item.pk, 'handoff',
                             item.version, confirmed=True)
        message = ' '.join(ctx.exception.messages)
        self.assertIn('story image could not be saved', message)
        self.assertNotIn('image_attach_failed', message)
        item.refresh_from_db()
        self.assertEqual(item.state, 'REVIEW')


class ImpactPerLgaMembersTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        zone, _ = Zone.objects.get_or_create(name='S60 Zone')
        cls.jega, _ = LGA.objects.get_or_create(name='Jega', zone=zone)
        cls.zuru, _ = LGA.objects.get_or_create(name='Zuru', zone=zone)
        ward, _ = Ward.objects.get_or_create(
            name='Jega Ward', lga=cls.jega)
        for i in range(3):
            User.objects.create_user(
                username=f's60_member_{i}', phone=f's60_member_{i}',
                role='GENERAL', status='VERIFIED',
                lga=cls.jega, ward=ward)
        User.objects.create_user(
            username='s60_pending', phone='s60_pending',
            role='GENERAL', status='PENDING', lga=cls.jega)

    def test_lga_cards_show_members_no_platform_total(self):
        response = self.client.get(reverse('core:impact'))
        self.assertEqual(response.status_code, 200)
        rows = {r['lga'].name: r
                for r in response.context['coverage_rows']}
        self.assertEqual(rows['Jega']['members'], 3)
        self.assertEqual(rows['Zuru']['members'], 0)
        self.assertIsNone(rows['Jega']['wards_active'])
        # Platform total stated nowhere: not in context totals,
        # not rendered as a statewide member figure.
        self.assertIsNone(
            response.context['coverage_totals']['members'])
        self.assertContains(response, '3 members')
        self.assertNotContains(response, 'total members')
        self.assertNotContains(response, 'Total members')
        self.assertNotContains(response, 'active members')

    def test_selected_lga_panel_shows_members(self):
        response = self.client.get(reverse('core:impact'),
                                   {'lga': self.jega.pk})
        self.assertContains(response, '<span>Members</span>')

    def test_public_api_per_lga_members_no_total(self):
        response = self.client.get('/api/v1/impact/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertNotIn('members', data['coverage']['totals'])
        self.assertNotIn('verified_members', data)
        jega = [r for r in data['coverage']['lgas']
                if r['lga_name'] == 'Jega'][0]
        self.assertEqual(jega['members'], 3)
        self.assertNotIn('wards_active', jega)
