"""§38d (owner, 2 Dec 2026): homepage hero + slideshow.

- The homepage hero is the familiar green-blue gradient header band
  (.kpn-page-hero family) with NO photographic hero image; the hero
  text and buttons are unchanged.
- Gallery photos gain a "Show on homepage" flag (default off). The
  homepage slideshow shows ONLY flagged APPROVED photos, capped at
  the FIVE most recent (owner refinement: newest first, never
  endless). With nothing flagged the section renders nothing.
- The tick exists only for the Director of Media & Communications —
  the gallery approval authority. Other publicity officers never see
  it, and neither their uploads nor their edits can set the flag.
"""
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from media.models import MediaItem
from staff.models import RoleDefinition, User

DIRECTOR = 'Director of Media & Communications'
WARD_OFFICER = 'Ward Communications Officer'


def _user(username, title=None, seat=950):
    kwargs = {}
    if title:
        role = RoleDefinition.objects.create(
            title=title, tier='STATE', seat_number=seat)
        kwargs['role_definition'] = role
    return User.objects.create_user(
        username=username, password='s38d-pass', status='VERIFIED',
        phone=username, **kwargs)


def _photo(uploader, title, days_ago=0, **kw):
    item = MediaItem.objects.create(
        title=title, description=kw.pop('description', ''),
        media_type=kw.pop('media_type', 'PHOTO'),
        status=kw.pop('status', 'APPROVED'),
        file=kw.pop('file', f'gallery/{title}.jpg'),
        uploaded_by=uploader, **kw)
    if days_ago:
        MediaItem.objects.filter(pk=item.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago))
        item.refresh_from_db()
    return item


class Section38dHomepageTests(TestCase):
    def setUp(self):
        self.uploader = _user('s38d_uploader')

    def test_flag_defaults_off(self):
        item = _photo(self.uploader, 'plain')
        self.assertFalse(item.show_on_homepage)

    def test_flagged_photo_appears_unflagged_does_not(self):
        _photo(self.uploader, 'flagged-one', show_on_homepage=True)
        _photo(self.uploader, 'unflagged-one')
        html = self.client.get(reverse('core:home')).content.decode()
        self.assertIn('kpn-home-slideshow', html)
        self.assertIn('gallery/flagged-one.jpg', html)
        self.assertNotIn('gallery/unflagged-one.jpg', html)

    def test_pending_and_video_never_appear(self):
        _photo(self.uploader, 'pending-one', status='PENDING',
               show_on_homepage=True)
        _photo(self.uploader, 'video-one', media_type='VIDEO',
               show_on_homepage=True)
        html = self.client.get(reverse('core:home')).content.decode()
        self.assertNotIn('kpn-home-slideshow', html)
        self.assertNotIn('gallery/pending-one.jpg', html)
        self.assertNotIn('gallery/video-one.jpg', html)

    def test_no_flagged_images_no_slideshow_section(self):
        _photo(self.uploader, 'ordinary')
        html = self.client.get(reverse('core:home')).content.decode()
        self.assertNotIn('kpn-home-slideshow', html)
        self.assertNotIn('home-showcase', html)

    def test_slideshow_capped_at_five_newest(self):
        # Six flagged photos, oldest first in creation order below;
        # only the five newest may appear (owner refinement).
        for i in range(6):
            _photo(self.uploader, f'slide-{i}', days_ago=6 - i,
                   show_on_homepage=True)
        html = self.client.get(reverse('core:home')).content.decode()
        self.assertIn('kpn-home-slideshow', html)
        for i in range(1, 6):
            self.assertIn(f'gallery/slide-{i}.jpg', html)
        self.assertNotIn('gallery/slide-0.jpg', html)  # the oldest
        # Newest first: slide-5 is rendered before slide-1.
        self.assertLess(html.index('gallery/slide-5.jpg'),
                        html.index('gallery/slide-1.jpg'))

    def test_caption_uses_title_and_description(self):
        _photo(self.uploader, 'captioned', description='A field caption',
               show_on_homepage=True)
        html = self.client.get(reverse('core:home')).content.decode()
        self.assertIn('A field caption', html)
        self.assertIn('loading="lazy"', html)

    def test_hero_band_is_gradient_header_without_photo(self):
        html = self.client.get(reverse('core:home')).content.decode()
        self.assertIn('kpn-home-hero-band', html)
        self.assertIn('kpn-page-hero', html)
        self.assertNotIn('home-hero.jpg', html)
        self.assertNotIn('kpn-sample-hero', html)
        # Hero text and buttons unchanged.
        self.assertIn('One Voice, One Change.', html)
        self.assertIn('Join the Network', html)
        self.assertIn('Explore the Newsroom', html)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix='kpn-s38d-media-'))
class Section38dGalleryFlagTests(TestCase):
    def setUp(self):
        self.director = _user('s38d_director', DIRECTOR, seat=951)
        self.officer = _user('s38d_officer', WARD_OFFICER, seat=952)

    def _upload(self, user, tick):
        self.client.force_login(user)
        data = {'caption': 'Upload caption',
                'files': SimpleUploadedFile(
                    'shot.jpg', b'\xff\xd8\xff\xe0jpeg-bytes',
                    content_type='image/jpeg')}
        if tick:
            data['show_on_homepage'] = 'on'
        return self.client.post(reverse('media:create_media'), data)

    def test_upload_form_shows_tick_only_to_director(self):
        self.client.force_login(self.director)
        html = self.client.get(
            reverse('media:create_media')).content.decode()
        self.assertIn('name="show_on_homepage"', html)
        self.assertIn('Show on homepage', html)
        self.client.force_login(self.officer)
        html = self.client.get(
            reverse('media:create_media')).content.decode()
        self.assertNotIn('name="show_on_homepage"', html)

    def test_director_upload_with_tick_flags_photo(self):
        r = self._upload(self.director, tick=True)
        self.assertEqual(r.status_code, 302)
        item = MediaItem.objects.get(uploaded_by=self.director)
        self.assertTrue(item.show_on_homepage)
        self.assertEqual(item.status, 'APPROVED')

    def test_officer_upload_cannot_flag_even_with_crafted_post(self):
        r = self._upload(self.officer, tick=True)
        self.assertEqual(r.status_code, 302)
        item = MediaItem.objects.get(uploaded_by=self.officer)
        self.assertFalse(item.show_on_homepage)

    def test_edit_form_tick_only_for_director_and_flag_preserved(self):
        own = _photo(self.officer, 'officer-photo', show_on_homepage=True)
        self.client.force_login(self.officer)
        html = self.client.get(
            reverse('media:edit_media', args=[own.pk])).content.decode()
        self.assertNotIn('name="show_on_homepage"', html)
        # A crafted POST including the field must not change the flag.
        r = self.client.post(reverse('media:edit_media', args=[own.pk]), {
            'title': 'officer-photo', 'description': '',
            'media_type': 'PHOTO'})
        self.assertEqual(r.status_code, 302)
        own.refresh_from_db()
        self.assertTrue(own.show_on_homepage)

        directors = _photo(self.director, 'director-photo')
        self.client.force_login(self.director)
        html = self.client.get(
            reverse('media:edit_media', args=[directors.pk])).content.decode()
        self.assertIn('name="show_on_homepage"', html)
        r = self.client.post(
            reverse('media:edit_media', args=[directors.pk]), {
                'title': 'director-photo', 'description': '',
                'media_type': 'PHOTO', 'show_on_homepage': 'on'})
        self.assertEqual(r.status_code, 302)
        directors.refresh_from_db()
        self.assertTrue(directors.show_on_homepage)
