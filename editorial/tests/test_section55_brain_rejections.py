"""§55 (owner order, 12 Dec 2026): "correct what's making the editorial
brain reject the muse auto publishing of some news".

Live evidence at investigation time: NEWS items 621 and 594 sat in
REVIEW with no duplicate similarity to anything published (publish-stage
failure), item 610 was an exact duplicate of a published story (correct
guard). Code audit found a family of false rejections of VALID news:

- the handover tells the other Muse to store structured source
  name + source URL fields, but the draft validator rejected those
  fields outright (invalid_draft_fields), losing the whole story;
- JSON nulls for optional fields (lga/image_url/notes) rejected the
  whole draft;
- category labels as written by humans ("Government/Governance")
  rejected; LGA names with the natural "LGA" suffix rejected;
- http:// image URLs rejected at submit; GIF/BMP/TIFF photos and
  photos over 5 MB rejected at publish instead of converted;
- image downloads used a bot user-agent with no referer, so
  hotlink-protected news photos failed (image_download_failed) and
  the story sat in REVIEW;
- evidence text over 20,000 chars and http:// source URLs rejected
  the submission; a dismissed duplicate could never be resubmitted;
- opportunity application links distinct from the source URL could
  never validate on submit-item; ISO datetimes as deadlines rejected.

Legitimate validation is unchanged: duplicates still blocked,
possible duplicates still wait for a human, a supplied image that
cannot be attached still blocks the publish (never imageless),
unknown non-metadata fields still reject.
"""
import base64
import io
import json
import os
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from campaigns.models import Campaign
from editorial.models import Item
from editorial.tests.helpers import media_director
from leadership.models import LGA, Zone

TOKEN = 's55-test-token'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}


def image_b64(fmt='PNG', size=(64, 64), colour='green'):
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', size, colour).save(buffer, format=fmt)
    return base64.b64encode(buffer.getvalue()).decode()


def noisy_jpeg_b64():
    """A valid JPEG comfortably over the 5 MB attach limit."""
    from PIL import Image
    raw = os.urandom(2600 * 2000 * 3)
    image = Image.frombytes('RGB', (2600, 2000), raw)
    buffer = io.BytesIO()
    image.save(buffer, format='JPEG', quality=95)
    data = buffer.getvalue()
    assert len(data) > 5 * 1024 * 1024, len(data)
    return base64.b64encode(data).decode()


NEWS_DRAFT = {
    'title': 'Kebbi farmers receive dry season inputs in Argungu',
    'body': 'Farmers in Argungu received dry season inputs today.',
    'category': 'AGRICULTURE',
    'what_happened': 'Inputs were distributed.',
    'where_and_when': 'Argungu, today.',
    'why_it_matters': 'Dry season farming can start.',
    'verification_note': 'Confirmed by the farmers association.',
}


@override_settings(KPN_EDITORIAL_ENABLED=True, KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True,
                   MEDIA_ROOT='/tmp/kpn-test-media')
class BrainFalseRejectionTests(TestCase):
    def setUp(self):
        self.director = media_director('s55_director')
        zone, _ = Zone.objects.get_or_create(name='S55 Zone')
        LGA.objects.get_or_create(name='Birnin Kebbi', zone=zone)

    def _submit(self, draft, url='https://example.com/s55-story',
                kind='NEWS', text='Evidence text.', **extra):
        payload = {'kind': kind, 'title': draft['title'], 'source_url': url,
                   'source_name': 'Example News', 'text': text,
                   'draft': draft}
        payload.update(extra)
        return self.client.post(
            reverse('editorial:brain_submit_item'),
            data=json.dumps(payload), content_type='application/json', **AUTH)

    def test_draft_source_fields_accepted_and_used(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64(),
                     source_name='Punch Nigeria',
                     source_url='https://punchng.com/s55-story/')
        response = self._submit(draft, url='https://example.com/s55-src')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertEqual(article.source_name, 'Punch Nigeria')
        self.assertEqual(article.source_url, 'https://punchng.com/s55-story/')

    def test_null_optional_fields_accepted(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64(), lga=None,
                     lgas=None, image_url=None, notes=None)
        response = self._submit(draft, url='https://example.com/s55-nulls')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())

    def test_harmless_metadata_fields_tolerated(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64(),
                     summary='Short summary.', tags=['kebbi', 'farmers'],
                     published_at='2026-12-12T08:00:00+01:00',
                     image_caption='Farmers at the distribution.')
        response = self._submit(draft, url='https://example.com/s55-meta')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())
        item = Item.objects.get(pk=response.json()['item_id'])
        self.assertNotIn('summary', item.draft)

    def test_category_label_variants_accepted(self):
        for index, category in enumerate(
                ('Government/Governance', 'Politics', 'Human Interest',
                 'Government and Governance')):
            draft = dict(NEWS_DRAFT, image_base64=image_b64(),
                         category=category,
                         title=['Kebbi governor approves new rural roads programme',
                         'ADC ward congress elects new executives in Yauri',
                         'Widow rebuilds her life through tailoring in Jega',
                         'State assembly passes supplementary budget'][index])
            response = self._submit(
                draft, url=f'https://example.com/s55-cat-{index}')
            self.assertEqual(response.status_code, 201,
                             (category, response.content))
            self.assertTrue(response.json()['published'],
                            (category, response.json()))

    def test_lga_with_lga_suffix_accepted(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64(),
                     lga='Birnin Kebbi LGA')
        response = self._submit(draft, url='https://example.com/s55-lga')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertEqual(article.lga.name, 'Birnin Kebbi')

    def test_http_image_url_accepted_and_downloaded_with_referer(self):
        from PIL import Image
        buffer = io.BytesIO()
        Image.new('RGB', (64, 64), 'green').save(buffer, format='JPEG')
        seen = {}

        def fake_get(url, **kwargs):
            seen['url'] = url
            seen['headers'] = kwargs.get('headers') or {}
            response = mock.Mock()
            response.content = buffer.getvalue()
            response.raise_for_status = lambda: None
            return response

        draft = dict(NEWS_DRAFT, image_url='http://cdn.example.com/photo.jpg')
        with mock.patch('editorial.publish.requests.get', side_effect=fake_get):
            response = self._submit(draft, url='https://example.com/s55-http-img')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())
        # Hotlink protection: the download identifies as a browser and
        # carries the source page as referer.
        self.assertIn('Mozilla', seen['headers'].get('User-Agent', ''))
        self.assertIn('example.com', seen['headers'].get('Referer', ''))

    def test_gif_and_bmp_images_converted_not_rejected(self):
        for index, fmt in enumerate(('GIF', 'BMP')):
            draft = dict(NEWS_DRAFT, image_base64=image_b64(fmt),
                         title=('Kebbi riverine communities get new boreholes' if fmt == 'GIF'
                         else 'Zuru emirate holds annual cultural festival'))
            response = self._submit(
                draft, url=f'https://example.com/s55-fmt-{index}')
            self.assertEqual(response.status_code, 201,
                             (fmt, response.content))
            self.assertTrue(response.json()['published'],
                            (fmt, response.json()))
            article = Campaign.objects.get(slug=response.json()['slug'])
            self.assertTrue(article.featured_image)

    def test_oversized_photo_downscaled_not_rejected(self):
        draft = dict(NEWS_DRAFT, image_base64=noisy_jpeg_b64())
        response = self._submit(draft, url='https://example.com/s55-big')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertTrue(article.featured_image)
        self.assertLessEqual(article.featured_image.size, 5 * 1024 * 1024)

    def test_long_evidence_truncated_not_rejected(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64())
        response = self._submit(draft, url='https://example.com/s55-long-ev',
                                text='Evidence. ' * 4000)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())

    def test_http_source_url_accepted(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64())
        response = self._submit(draft, url='http://example.com/s55-http-src')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())

    def test_dismissed_duplicate_can_be_resubmitted(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64())
        first = self._submit(draft, url='https://example.com/s55-retry')
        self.assertTrue(first.json()['published'])
        item = Item.objects.get(pk=first.json()['item_id'])
        # Simulate the desk dismissing it, then the brain resubmitting
        # the same source with a corrected, different story.
        Campaign.objects.all().delete()
        item.state = 'DISMISSED'
        item.save()
        draft2 = dict(NEWS_DRAFT, image_base64=image_b64(),
                      title='Argungu irrigation scheme expands to new wards')
        second = self._submit(draft2, url='https://example.com/s55-retry')
        self.assertEqual(second.status_code, 201, second.content)
        self.assertTrue(second.json()['published'], second.json())

    def test_duplicate_candidate_response_identifies_existing_item(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64())
        first = self._submit(draft, url='https://example.com/s55-dupe')
        self.assertTrue(first.json()['published'])
        second = self._submit(draft, url='https://example.com/s55-dupe')
        self.assertEqual(second.status_code, 400)
        body = second.json()
        self.assertEqual(body['code'], 'duplicate_candidate')
        self.assertEqual(body['item_id'], first.json()['item_id'])
        self.assertIn('state', body)

    def test_opportunity_application_links_evidence_accepted(self):
        draft = {
            'title': 'Kebbi Youth Digital Skills Scholarship 2027',
            'body': 'A scholarship for Kebbi youth to learn digital skills.',
            'provider': 'Example Foundation', 'category': 'SCHOLARSHIP',
            'application_link': 'https://apply.example.com/kebbi-2027',
            'deadline': '2027-03-01T23:59:00+01:00',
        }
        response = self._submit(
            draft, url='https://example.com/s55-opp', kind='OPPORTUNITY',
            application_links=['https://apply.example.com/kebbi-2027'])
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())

    def test_possible_duplicate_error_names_the_match(self):
        draft = dict(NEWS_DRAFT, image_base64=image_b64())
        first = self._submit(draft, url='https://example.com/s55-possible-1')
        self.assertTrue(first.json()['published'])
        # Near-identical headline (0.85-0.92 similar): still held for a
        # human, but the brain is told WHAT it resembles.
        draft2 = dict(NEWS_DRAFT, image_base64=image_b64(),
                      title='Kebbi farmers receive dry season inputs at Argungu centre')
        second = self._submit(draft2, url='https://example.com/s55-possible-2')
        self.assertEqual(second.status_code, 201, second.content)
        body = second.json()
        self.assertFalse(body['published'])
        self.assertEqual(body['publish_error'], 'possible_duplicate')
        self.assertIn('Argungu', body.get('publish_error_detail', ''))
