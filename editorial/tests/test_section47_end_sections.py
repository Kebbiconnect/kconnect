"""§47 (owner, 9 Dec 2026): the article end sections on the editorial
side — the desk form carries the four fields in their own box at the
bottom (NEWS items only), the brain submits them as draft fields and
publishing stores them on the article, the desk handoff carries them
too, and the staff API draft save (the app desk form) writes through
the same service.
"""
import json

from django.test import TestCase, override_settings
from django.urls import reverse

from campaigns.models import Campaign
from editorial import brain
from editorial.forms import DraftForm
from editorial.models import Item
from editorial.publish import publish_brain_item
from editorial.services import act
from editorial.tests.helpers import media_director

SECTIONS = {
    'what_happened': 'The governor announced a new grant scheme.',
    'where_and_when': 'Birnin Kebbi, on Monday 8 December 2026.',
    'why_it_matters': 'Traders in the central market will benefit.',
    'verification_note': 'KPN confirmed the announcement with the ministry.',
}


def news_item(**kw):
    defaults = dict(
        key='s47-news', kind='NEWS', title='Grant Story', state='REVIEW',
        source_url='https://example.com/grant',
        original={'title': 'Grant Story', 'text': 'Evidence text',
                  'source_url': 'https://example.com/grant'},
        draft={'title': 'Grant Story', 'body': 'The story body.',
               'category': 'GOVERNANCE', **SECTIONS})
    defaults.update(kw)
    return Item.objects.create(**defaults)


class DeskFormTests(TestCase):
    def test_news_form_has_four_end_section_boxes(self):
        form = DraftForm(item=news_item())
        self.assertEqual(
            [f.name for f in form.end_section_bound],
            ['what_happened', 'where_and_when', 'why_it_matters',
             'verification_note'])
        labels = {f.name: f.label for f in form.end_section_bound}
        self.assertEqual(labels['what_happened'], 'What happened')
        self.assertEqual(labels['where_and_when'], 'Where and when')
        self.assertEqual(labels['why_it_matters'], 'Why it matters')
        self.assertEqual(labels['verification_note'], 'Verification status')
        self.assertEqual(form['what_happened'].value(),
                         SECTIONS['what_happened'])

    def test_opportunity_form_has_no_end_section_boxes(self):
        item = Item.objects.create(
            key='s47-opp', kind='OPPORTUNITY', title='Opp', state='REVIEW',
            original={'title': 'Opp', 'text': 'E'},
            draft={'title': 'Opp', 'body': 'B', 'provider': 'P'})
        form = DraftForm(item=item)
        self.assertEqual(form.end_section_bound, [])

    def test_desk_page_renders_the_boxes(self):
        director = media_director('s47_desk_director')
        item = news_item()
        self.client.force_login(director)
        response = self.client.get(reverse('editorial:detail', args=[item.pk]))
        self.assertEqual(response.status_code, 200)
        for name in SECTIONS:
            self.assertContains(response, f'name="{name}"')
        self.assertContains(response, 'editorial-end-sections')
        self.assertContains(response, 'Verification status')


@override_settings(KPN_EDITORIAL_ENABLED=True,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class BrainPathTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s47_brain_director')

    def test_brain_validation_accepts_the_four_fields(self):
        item = news_item()
        draft = {'title': 'Grant Story', 'body': 'The story body.',
                 'category': 'GOVERNANCE', **SECTIONS}
        brain.validate_draft(item, draft)  # must not raise

    def test_publish_stores_sections_on_the_article(self):
        item = news_item()
        result = publish_brain_item(item)
        self.assertTrue(result['published'])
        article = Campaign.objects.get(slug=result['slug'])
        for field, text in SECTIONS.items():
            self.assertEqual(getattr(article, field), text)
        self.assertNotIn('What happened', article.content)

    def test_desk_handoff_stores_sections_on_the_article(self):
        item = news_item()
        item = act(self.director, item.pk, 'handoff', item.version,
                   confirmed=True)
        article = item.article
        self.assertIsNotNone(article)
        for field, text in SECTIONS.items():
            self.assertEqual(getattr(article, field), text)


class StaffApiDraftSaveTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s47_api_director')

    def test_app_desk_save_writes_the_four_fields(self):
        from rest_framework.test import APIClient
        item = news_item()
        client = APIClient()
        client.force_authenticate(user=self.director)
        payload = {'title': 'Grant Story', 'body': 'The story body.',
                   'category': 'GOVERNANCE', 'notes': '',
                   'version': item.version,
                   **{k: f'Edited: {v}' for k, v in SECTIONS.items()}}
        response = client.post(
            f'/api/v1/editorial/{item.pk}/',
            data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        for field in SECTIONS:
            self.assertEqual(item.draft[field], f'Edited: {SECTIONS[field]}')
