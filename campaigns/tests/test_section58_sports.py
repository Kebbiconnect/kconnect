"""§58 (owner decision, 13 Dec 2026): Sports in the Newsroom.

No public /sports/ page and no Newsroom-menu Sports entry. Sports
stories publish into the Newsroom with the SPORTS category AND the
"Sports" tag (the site's first tag support: campaigns.Tag, seeded
by migration 0013, auto-applied on save). Pins: category + tag
exist, brain validation/normalisation, brain submit→auto-publish
end to end (Newsroom + sports filter + tag listing + homepage
strip), desk/CMS selectors, API category/tag filter + tags field,
and that /sports/ does not exist.
"""
import base64
import io
import json

from django.test import TestCase, override_settings
from django.urls import reverse

from campaigns.forms import ArticleForm
from campaigns.models import Campaign, Tag
from editorial import brain
from editorial.brain import validate_draft
from editorial.forms import DraftForm
from editorial.models import Item
from editorial.publish import publish_brain_item
from editorial.services import act, save_review
from editorial.tests.helpers import make_user, media_director

TOKEN = 's58-test-token'
AUTH = {'HTTP_AUTHORIZATION': f'Bearer {TOKEN}'}
YT = 'dQw4w9WgXcQ'


def image_b64():
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (64, 64), 'green').save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode()


def make_article(author, title, slug, category='SPORTS', **kw):
    kw.setdefault('content', 'Body text.')
    kw.setdefault('status', 'PUBLISHED')
    from django.utils import timezone
    kw.setdefault('published_at', timezone.now())
    return Campaign.objects.create(
        author=author, title=title, slug=slug, category=category, **kw)


class SportsCategoryAndTagTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s58_author', title='President')

    def test_sports_category_exists(self):
        self.assertEqual(dict(Campaign.CATEGORY_CHOICES).get('SPORTS'),
                         'Sports')

    def test_sports_tag_seeded(self):
        self.assertTrue(Tag.objects.filter(
            slug='sports', name='Sports').exists())

    def test_sports_story_auto_carries_sports_tag(self):
        article = make_article(self.author, 'Dambe final', 's58-dambe')
        self.assertEqual([t.slug for t in article.tags.all()], ['sports'])

    def test_non_sports_story_has_no_sports_tag(self):
        article = make_article(self.author, 'Roads', 's58-roads',
                               category='INFRASTRUCTURE')
        self.assertEqual(list(article.tags.all()), [])

    def test_apply_tag_names_normalises(self):
        article = make_article(self.author, 'Match', 's58-match',
                               category='GENERAL')
        article.apply_tag_names([' sports ', 'SPORTS', 'Kebbi United', ''])
        self.assertEqual(
            sorted(t.slug for t in article.tags.all()),
            ['kebbi-united', 'sports'])
        self.assertEqual(article.tags.get(slug='sports').name, 'Sports')

    def test_no_sports_page(self):
        self.assertEqual(self.client.get('/sports/').status_code, 404)


class BrainSportsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s58_director')

    def make_item(self, draft, key='s58-item'):
        return Item.objects.create(
            key=key, kind='NEWS', title=draft['title'], state='REVIEW',
            source_url='https://example.com/sport',
            original={'title': draft['title'], 'text': 'Evidence',
                      'source_url': 'https://example.com/sport'},
            draft=draft)

    def test_brain_category_label_and_code(self):
        self.assertEqual(brain._normalise_category('NEWS', 'Sports'),
                         'SPORTS')
        self.assertEqual(brain._normalise_category('NEWS', 'SPORTS'),
                         'SPORTS')

    def test_draft_tags_normalised_and_sports_auto_added(self):
        draft = {'title': 'Kebbi United win', 'body': 'They won.',
                 'category': 'Sports', 'tags': ['football', 'Football']}
        result = validate_draft(self.make_item(draft), dict(draft))
        self.assertEqual(result['category'], 'SPORTS')
        self.assertEqual(result['tags'], ['Sports', 'football'])

    def test_draft_sports_tag_casing_normalised(self):
        draft = {'title': 'Dambe night', 'body': 'Bouts held.',
                 'category': 'SPORTS', 'tags': ['sports']}
        result = validate_draft(self.make_item(draft), dict(draft))
        self.assertEqual(result['tags'], ['Sports'])

    def test_publish_carries_category_tag_and_video(self):
        item = self.make_item({
            'title': 'Kebbi United win away', 'body': 'They won 2-0.',
            'category': 'SPORTS', 'tags': ['Sports'],
            'video_url': f'https://youtu.be/{YT}'})
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        item.refresh_from_db()
        article = item.article
        self.assertEqual(article.category, 'SPORTS')
        self.assertIn('sports', [t.slug for t in article.tags.all()])
        self.assertEqual(article.video_url,
                         f'https://www.youtube.com/watch?v={YT}')
        # Appears in the normal Newsroom flow, the sports filter and
        # the tag listing.
        for params in ({}, {'category': 'SPORTS'}, {'tag': 'sports'}):
            response = self.client.get(reverse('campaigns:newsroom'),
                                       params)
            self.assertContains(response, 'Kebbi United win away')
        detail = self.client.get(
            reverse('campaigns:article_detail', args=[article.slug]))
        self.assertContains(detail, '?tag=sports')
        self.assertContains(detail, 'kpn-video-card')


@override_settings(KPN_EDITORIAL_ENABLED=True,
                   KPN_EDITORIAL_BRAIN_TOKEN=TOKEN,
                   KPN_EDITORIAL_AUTO_PUBLISH=True, MEDIA_ROOT='/tmp/kpn-test-media')
class BrainSubmitSportsEndToEndTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s58_submit_director')

    def test_submit_item_auto_publishes_sports_story(self):
        payload = {
            'kind': 'NEWS',
            'title': 'Kebbi United win a big away match',
            'text': 'Evidence text.',
            'source_url': 'https://example.com/kebbi-united-win',
            'source_name': 'Example Sports',
            'draft': {
                'title': 'Kebbi United win a big away match',
                'body': 'Kebbi United won the match on Sunday.',
                'category': 'SPORTS',
                'tags': ['Sports'],
                'source_name': 'Example Sports',
                'source_url': 'https://example.com/kebbi-united-win',
                'video_url': f'https://youtu.be/{YT}',
                'image_base64': image_b64(),
            },
        }
        response = self.client.post(
            '/editorial/brain/submit-item/',
            data=json.dumps(payload), content_type='application/json',
            **AUTH)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['published'], response.json())
        article = Campaign.objects.get(slug=response.json()['slug'])
        self.assertEqual(article.category, 'SPORTS')
        self.assertIn('sports', [t.slug for t in article.tags.all()])
        home = self.client.get('/')
        self.assertContains(home, 'kpn-sports-strip')
        self.assertContains(home, 'Kebbi United win a big away match')
        self.assertContains(home, '?category=SPORTS')


class DeskAndCmsSportsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s58_desk_director')

    def make_item(self, draft=None, key='s58-desk'):
        return Item.objects.create(
            key=key, kind='NEWS', title='Sports Story', state='REVIEW',
            source_url='https://example.com/sport',
            original={'title': 'Sports Story', 'text': 'Evidence',
                      'source_url': 'https://example.com/sport'},
            draft=draft or {'title': 'Sports Story', 'body': 'Body.',
                            'category': 'SPORTS', 'notes': '',
                            'tags': ['Sports']})

    def test_desk_form_offers_sports_category_and_tag(self):
        form = DraftForm(item=self.make_item())
        self.assertIn(('SPORTS', 'Sports'),
                      list(form.fields['category'].choices))
        self.assertEqual([f.name for f in form.tag_bound], ['tags'])
        labels = [t.name for t in form.fields['tags'].queryset]
        self.assertIn('Sports', labels)
        sports = Tag.objects.get(slug='sports')
        self.assertIn(sports.pk, form['tags'].value())

    def test_desk_save_and_handoff_carry_sports(self):
        item = self.make_item()
        item = save_review(self.director, item.pk, {
            'title': 'Sports Story', 'body': 'Body.',
            'category': 'SPORTS', 'notes': '', 'tags': ['Sports']},
            item.version)
        self.assertEqual(item.draft['tags'], ['Sports'])
        item = act(self.director, item.pk, 'handoff', item.version,
                   confirmed=True)
        self.assertEqual(item.article.category, 'SPORTS')
        self.assertIn('sports',
                      [t.slug for t in item.article.tags.all()])

    def test_desk_detail_post_saves_tags(self):
        # Regression: the desk form's cleaned tags are Tag records;
        # save_review carries tag names. The detail POST must save.
        from django.urls import reverse as _reverse
        item = self.make_item()
        sports = Tag.objects.get(slug='sports')
        self.client.force_login(self.director)
        response = self.client.post(
            _reverse('editorial:detail', args=[item.pk]), {
                'version': item.version, 'title': 'Sports Story',
                'body': 'Body.', 'category': 'SPORTS', 'notes': '',
                'tags': [str(sports.pk)]})
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.draft['tags'], ['Sports'])

    def test_desk_tag_selector_on_signal_and_impact(self):
        # Brain validation stores tags for SIGNAL/IMPACT too, so the
        # desk selector must exist there, not only on NEWS.
        for kind in ('SIGNAL', 'IMPACT'):
            item = Item.objects.create(
                key=f's58-desk-{kind.lower()}', kind=kind,
                title='Tagged', state='REVIEW',
                original={'title': 'Tagged'},
                draft={'title': 'Tagged', 'body': 'Body.',
                       'tags': ['Sports']})
            form = DraftForm(item=item)
            self.assertEqual([f.name for f in form.tag_bound], ['tags'])
            self.assertIn('Sports',
                          [t.name for t in form.fields['tags'].queryset])

    def test_cms_form_offers_sports_and_tag_selector(self):
        form = ArticleForm()
        self.assertIn(('SPORTS', 'Sports'),
                      list(form.fields['category'].choices))
        self.assertIn('Sports',
                      [t.name for t in form.fields['tags'].queryset])


class NewsroomAndApiSportsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s58_web_author', title='President')

    def test_newsroom_sports_chip_and_filter(self):
        make_article(self.author, 'Dambe champions crowned', 's58-web-1')
        make_article(self.author, 'New boreholes commissioned',
                     's58-web-2', category='INFRASTRUCTURE')
        response = self.client.get(reverse('campaigns:newsroom'),
                                   {'category': 'SPORTS'})
        # §60: hero pill row removed; §59 category selector is the one control.
        self.assertNotContains(response, 'kpn-news-chip')
        self.assertContains(response, 'value="SPORTS"')
        self.assertContains(response, 'Dambe champions crowned')
        self.assertNotContains(response, 'New boreholes commissioned')
        self.assertContains(response, 'Sports in the KPN Newsroom')
        tag_response = self.client.get(reverse('campaigns:newsroom'),
                                       {'tag': 'sports'})
        self.assertContains(tag_response, 'Dambe champions crowned')
        self.assertNotContains(tag_response,
                               'New boreholes commissioned')

    def test_homepage_strip_shows_and_hides(self):
        home = self.client.get('/')
        self.assertNotContains(home, 'kpn-sports-strip')
        make_article(self.author, 'Kebbi United late winner', 's58-home-1')
        home = self.client.get('/')
        self.assertContains(home, 'kpn-sports-strip')
        self.assertContains(home, 'Kebbi United late winner')
        self.assertContains(home, 'More sports in the Newsroom')

    def test_api_category_and_tag_filter_and_tags_field(self):
        make_article(self.author, 'NPFL story', 's58-api-1')
        make_article(self.author, 'Market story', 's58-api-2',
                     category='MARKETS')
        for params in ({'category': 'SPORTS'}, {'tag': 'sports'}):
            response = self.client.get('/api/v1/newsroom/', params)
            self.assertEqual(response.status_code, 200)
            results = response.json()['results']
            self.assertEqual([r['slug'] for r in results], ['s58-api-1'])
            self.assertEqual(results[0]['category'], 'SPORTS')
            self.assertEqual(results[0]['category_label'], 'Sports')
            self.assertEqual(results[0]['tags'],
                             [{'name': 'Sports', 'slug': 'sports'}])
