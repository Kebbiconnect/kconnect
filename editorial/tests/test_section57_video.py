"""§57 (owner, 13 Dec 2026): embedded video through the brain,
the editorial desk and the article form. YouTube/TikTok/Facebook
only; Instagram and other sites reject with stable codes; the
published record carries the canonical link."""
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from campaigns.forms import ArticleForm
from editorial.brain import BrainError, validate_draft
from editorial.forms import DraftForm
from editorial.models import Item
from editorial.publish import publish_brain_item
from editorial.services import act, save_review
from editorial.tests.helpers import media_director

YT = 'dQw4w9WgXcQ'
TT = '7312345678901234567'


def make_item(kind='NEWS', key='s57-item', draft=None, **kw):
    defaults = dict(
        key=key, kind=kind, title='Video Story', state='REVIEW',
        source_url='https://example.com/story',
        original={'title': 'Video Story', 'text': 'Evidence',
                  'source_url': 'https://example.com/story'},
        draft=draft or {'title': 'Video Story', 'body': 'The body.',
                        'category': 'GENERAL', 'notes': ''})
    defaults.update(kw)
    return Item.objects.create(**defaults)


class BrainVideoValidationTests(TestCase):
    def test_news_video_accepted_and_canonicalised(self):
        item = make_item()
        draft = dict(item.draft, video_url=f'youtu.be/{YT}?si=share')
        result = validate_draft(item, draft)
        self.assertEqual(result['video_url'],
                         f'https://www.youtube.com/watch?v={YT}')

    def test_all_publishing_kinds_accept_video(self):
        drafts = {
            'NEWS': {'title': 'T', 'body': 'B', 'category': 'GENERAL'},
            'OPPORTUNITY': {'title': 'T', 'body': 'B', 'provider': 'P',
                            'category': 'GRANT'},
            'SIGNAL': {'title': 'T', 'category': 'GENERAL',
                       'signal_observation': 'Seen',
                       'body': 'Evidence: e\nInterpretation: i\n'
                               'What is unknown: u\nWhat to watch: w'},
            'VOICE': {'title': 'T', 'body': 'Words', 'author': 'Amina',
                      'platform': 'FACEBOOK',
                      'location_details': 'Birnin Kebbi',
                      'category': 'COMMUNITY',
                      'source_url': 'https://facebook.com/x/posts/1'},
            'IMPACT': {'title': 'T', 'body': 'B', 'category': 'GENERAL',
                       'consent_confirmed': True,
                       'consent_basis': 'WRITTEN'},
        }
        for kind, draft in drafts.items():
            item = make_item(kind=kind, key=f's57-{kind.lower()}',
                             draft=dict(draft))
            result = validate_draft(
                item, dict(draft,
                           video_url=f'https://www.tiktok.com/@a.b/video/{TT}'))
            self.assertEqual(
                result['video_url'],
                f'https://www.tiktok.com/@a.b/video/{TT}', kind)

    def test_instagram_rejected_with_stable_code(self):
        item = make_item()
        with self.assertRaises(BrainError) as caught:
            validate_draft(item, dict(
                item.draft,
                video_url='https://www.instagram.com/reel/AbC123xYz/'))
        self.assertEqual(caught.exception.code,
                         'instagram_video_not_supported')
        self.assertIn('Instagram', caught.exception.detail)

    def test_unsupported_and_malformed_codes(self):
        item = make_item()
        with self.assertRaises(BrainError) as caught:
            validate_draft(item, dict(item.draft,
                                      video_url='https://vimeo.com/123'))
        self.assertEqual(caught.exception.code,
                         'unsupported_video_provider')
        with self.assertRaises(BrainError) as caught:
            validate_draft(item, dict(
                item.draft, video_url='https://www.youtube.com/watch?v=x'))
        self.assertEqual(caught.exception.code, 'invalid_video_url')

    def test_blank_and_null_video_mean_no_video(self):
        item = make_item()
        result = validate_draft(item, dict(item.draft, video_url=None))
        self.assertEqual(result['video_url'], '')


class BrainPublishVideoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s57_director')

    def test_news_publish_carries_video_to_article_page(self):
        item = make_item(draft={
            'title': 'Video Story', 'body': 'The body.',
            'category': 'GENERAL', 'notes': '',
            'video_url': f'https://youtu.be/{YT}'})
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        item.refresh_from_db()
        self.assertEqual(item.article.video_url,
                         f'https://www.youtube.com/watch?v={YT}')
        response = self.client.get(
            reverse('campaigns:article_detail', args=[item.article.slug]))
        self.assertContains(response, 'kpn-video-card')
        self.assertContains(response, f'data-video-id="{YT}"')
        # Facade only: no player loads before the tap.
        self.assertNotContains(response, 'youtube-nocookie.com/embed')
        self.assertNotContains(response, 'autoplay')


class DeskVideoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s57_desk_director')

    def test_desk_form_has_video_box_prefilled(self):
        item = make_item(draft={
            'title': 'Video Story', 'body': 'The body.',
            'category': 'GENERAL', 'notes': '',
            'video_url': f'https://www.youtube.com/watch?v={YT}'})
        form = DraftForm(item=item)
        self.assertEqual([f.name for f in form.video_bound], ['video_url'])
        self.assertEqual(form['video_url'].label, 'Video link')
        self.assertEqual(form['video_url'].value(),
                         f'https://www.youtube.com/watch?v={YT}')

    def test_report_edit_form_has_no_video_box(self):
        item = make_item(kind='REPORT_EDIT', key='s57-report',
                         draft={'title': 'T', 'content': 'C'})
        form = DraftForm(item=item)
        self.assertEqual(form.video_bound, [])
        self.assertNotIn('video_url', form.fields)

    def test_save_review_canonicalises_and_handoff_carries(self):
        item = make_item(key='s57-save')
        item = save_review(self.director, item.pk, {
            'title': 'Video Story', 'body': 'The body.',
            'category': 'GENERAL', 'notes': '',
            'video_url': f'youtu.be/{YT}?si=x'}, item.version)
        self.assertEqual(item.draft['video_url'],
                         f'https://www.youtube.com/watch?v={YT}')
        item = act(self.director, item.pk, 'handoff', item.version,
                   confirmed=True)
        self.assertEqual(item.article.video_url,
                         f'https://www.youtube.com/watch?v={YT}')

    def test_save_review_rejects_instagram(self):
        item = make_item(key='s57-ig')
        with self.assertRaises(ValidationError) as caught:
            save_review(self.director, item.pk, {
                'title': 'Video Story', 'body': 'The body.',
                'category': 'GENERAL', 'notes': '',
                'video_url': 'https://www.instagram.com/reel/AbC123xYz/'},
                item.version)
        self.assertIn('Instagram', str(caught.exception))

    def test_absent_video_key_preserves_draft_video(self):
        item = make_item(key='s57-keep', draft={
            'title': 'Video Story', 'body': 'The body.',
            'category': 'GENERAL', 'notes': '',
            'video_url': f'https://www.youtube.com/watch?v={YT}'})
        item = save_review(self.director, item.pk, {
            'title': 'Video Story', 'body': 'Edited body.',
            'category': 'GENERAL', 'notes': ''}, item.version)
        self.assertEqual(item.draft['video_url'],
                         f'https://www.youtube.com/watch?v={YT}')

    def test_empty_video_box_clears(self):
        item = make_item(key='s57-clear', draft={
            'title': 'Video Story', 'body': 'The body.',
            'category': 'GENERAL', 'notes': '',
            'video_url': f'https://www.youtube.com/watch?v={YT}'})
        item = save_review(self.director, item.pk, {
            'title': 'Video Story', 'body': 'The body.',
            'category': 'GENERAL', 'notes': '', 'video_url': ''},
            item.version)
        self.assertEqual(item.draft['video_url'], '')


class ArticleFormVideoTests(TestCase):
    def base_data(self, **over):
        data = {'title': 'A story', 'category': 'GENERAL',
                'verification_status': 'DEVELOPING',
                'reporter_credit': 'KPN_EDITORIAL'}
        data.update(over)
        return data

    def test_form_accepts_and_canonicalises(self):
        form = ArticleForm(data=self.base_data(video_url=f'youtu.be/{YT}'))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['video_url'],
                         f'https://www.youtube.com/watch?v={YT}')

    def test_form_rejects_instagram_with_clear_message(self):
        form = ArticleForm(data=self.base_data(
            video_url='https://www.instagram.com/reel/AbC123xYz/'))
        self.assertFalse(form.is_valid())
        self.assertIn('Instagram videos cannot be added here',
                      str(form.errors['video_url'][0]))
