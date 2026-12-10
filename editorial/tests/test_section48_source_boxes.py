"""§48 (owner, 10 Dec 2026): Source name + Source link boxes on the
editorial desk form. Saving persists to item.source_url and
original['source_name'] — exactly where the publish paths read them —
so a desk-published article carries its Source button. The staff API
draft save (app desk) accepts the same fields through save_review.
"""
import json

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from campaigns.models import Campaign
from campaigns.source_backfill import source_name_for
from editorial.forms import DraftForm
from editorial.models import Item, Source
from editorial.services import act, save_review
from editorial.tests.helpers import media_director


def news_item(key='s48-news', **kw):
    defaults = dict(
        key=key, kind='NEWS', title='Grant Story', state='REVIEW',
        source_url='https://example.com/grant',
        original={'title': 'Grant Story', 'text': 'Evidence text',
                  'source_url': 'https://example.com/grant',
                  'source_name': 'Example News'},
        draft={'title': 'Grant Story', 'body': 'The story body.',
               'category': 'GOVERNANCE', 'notes': ''})
    defaults.update(kw)
    return Item.objects.create(**defaults)


def draft_payload(item, **over):
    data = {'title': 'Grant Story', 'body': 'The story body.',
            'category': 'GOVERNANCE', 'notes': ''}
    data.update(over)
    return data


class DeskFormSourceTests(TestCase):
    def test_news_form_has_source_boxes_prefilled(self):
        form = DraftForm(item=news_item())
        self.assertEqual([f.name for f in form.source_bound],
                         ['source_name', 'source_url'])
        labels = {f.name: f.label for f in form.source_bound}
        self.assertEqual(labels['source_name'], 'Source name')
        self.assertEqual(labels['source_url'], 'Source link')
        self.assertEqual(form['source_name'].value(), 'Example News')
        self.assertEqual(form['source_url'].value(),
                         'https://example.com/grant')

    def test_publishing_kinds_have_source_boxes(self):
        for kind in ('SIGNAL', 'VOICE', 'IMPACT', 'OPPORTUNITY'):
            item = Item.objects.create(
                key=f's48-{kind.lower()}', kind=kind, title='T',
                state='REVIEW', original={'title': 'T', 'text': 'E'},
                draft={'title': 'T', 'body': 'B'})
            form = DraftForm(item=item)
            self.assertEqual([f.name for f in form.source_bound],
                             ['source_name', 'source_url'], kind)

    def test_report_edit_form_has_no_source_boxes(self):
        item = Item.objects.create(
            key='s48-report', kind='REPORT_EDIT', title='T', state='REVIEW',
            original={'title': 'T'}, draft={'title': 'T', 'content': 'C'})
        form = DraftForm(item=item)
        self.assertEqual(form.source_bound, [])
        self.assertNotIn('source_url', form.fields)

    def test_desk_page_renders_source_boxes(self):
        director = media_director('s48_desk_director')
        item = news_item()
        self.client.force_login(director)
        response = self.client.get(reverse('editorial:detail', args=[item.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="source_name"')
        self.assertContains(response, 'name="source_url"')
        self.assertContains(response, 'editorial-source')
        self.assertContains(response, 'Source link')


@override_settings(KPN_EDITORIAL_ENABLED=True,
                   KPN_EDITORIAL_AUTO_PUBLISH=True)
class DeskSaveSourceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s48_save_director')

    def test_save_persists_source_where_publish_reads_it(self):
        item = news_item(key='s48-save', source_url='',
                         original={'title': 'Grant Story', 'text': 'E'})
        item = save_review(self.director, item.pk, draft_payload(
            item, source_name='Punch Newspapers',
            source_url='https://punchng.com/grant/'), item.version)
        item.refresh_from_db()
        self.assertEqual(item.source_url, 'https://punchng.com/grant/')
        self.assertEqual(item.original['source_url'],
                         'https://punchng.com/grant/')
        self.assertEqual(item.original['source_name'], 'Punch Newspapers')
        self.assertNotIn('source_url', item.draft)
        self.assertNotIn('source_name', item.draft)

    def test_publish_after_desk_save_shows_source_button(self):
        item = news_item(key='s48-publish', source_url='',
                         original={'title': 'Grant Story', 'text': 'E'})
        item = save_review(self.director, item.pk, draft_payload(
            item, source_name='Punch Newspapers',
            source_url='https://punchng.com/grant/'), item.version)
        item = act(self.director, item.pk, 'handoff', item.version,
                   confirmed=True)
        article = item.article
        self.assertIsNotNone(article)
        self.assertEqual(article.source_name, 'Punch Newspapers')
        self.assertEqual(article.source_url, 'https://punchng.com/grant/')
        response = self.client.get(
            reverse('campaigns:article_detail', args=[article.slug]))
        self.assertContains(response, 'Source: Punch Newspapers')
        self.assertContains(response, 'href="https://punchng.com/grant/"')

    def test_clearing_source_boxes_clears_attribution(self):
        item = news_item(key='s48-clear')
        item = save_review(self.director, item.pk, draft_payload(
            item, source_name='', source_url=''), item.version)
        item.refresh_from_db()
        self.assertEqual(item.source_url, '')
        self.assertEqual(item.original['source_url'], '')
        self.assertEqual(item.original['source_name'], '')
        item = act(self.director, item.pk, 'handoff', item.version,
                   confirmed=True)
        self.assertEqual(item.article.source_url, '')
        self.assertEqual(item.article.source_name, '')

    def test_absent_source_keys_leave_source_untouched(self):
        item = news_item(key='s48-absent')
        item = save_review(self.director, item.pk, draft_payload(item),
                           item.version)
        item.refresh_from_db()
        self.assertEqual(item.source_url, 'https://example.com/grant')
        self.assertEqual(item.original['source_name'], 'Example News')

    def test_invalid_source_link_rejected(self):
        item = news_item(key='s48-invalid')
        with self.assertRaises(ValidationError):
            save_review(self.director, item.pk, draft_payload(
                item, source_url='not a url'), item.version)
        item.refresh_from_db()
        self.assertEqual(item.source_url, 'https://example.com/grant')

    def test_owner_edited_name_beats_monitored_source_name(self):
        source = Source.objects.create(
            name='Monitored Feed', kind='NEWS',
            url='https://example.com/feed')
        item = news_item(key='s48-fk', source=source,
                         original={'title': 'Grant Story', 'text': 'E',
                                   'source_url': 'https://example.com/grant',
                                   'source_name': 'Monitored Feed'})
        self.assertEqual(source_name_for(item), 'Monitored Feed')
        item = save_review(self.director, item.pk, draft_payload(
            item, source_name='The Real Publisher',
            source_url='https://example.com/grant'), item.version)
        item.refresh_from_db()
        self.assertEqual(source_name_for(item), 'The Real Publisher')
        item = act(self.director, item.pk, 'handoff', item.version,
                   confirmed=True)
        self.assertEqual(item.article.source_name, 'The Real Publisher')


class StaffApiSourceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = media_director('s48_api_director')

    def test_app_desk_save_accepts_source_fields(self):
        from rest_framework.test import APIClient
        item = news_item(key='s48-api', source_url='',
                         original={'title': 'Grant Story', 'text': 'E'})
        client = APIClient()
        client.force_authenticate(user=self.director)
        payload = draft_payload(
            item, source_name='Daily Trust',
            source_url='https://dailytrust.com/grant/',
            version=item.version)
        response = client.post(
            f'/api/v1/editorial/{item.pk}/',
            data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        item.refresh_from_db()
        self.assertEqual(item.source_url, 'https://dailytrust.com/grant/')
        self.assertEqual(item.original['source_name'], 'Daily Trust')
        data = response.json()
        self.assertEqual(data['source_name'], 'Daily Trust')
        self.assertEqual(data['source_url'],
                         'https://dailytrust.com/grant/')

    def test_detail_exposes_resolved_source(self):
        from rest_framework.test import APIClient
        item = news_item(key='s48-api-get')
        client = APIClient()
        client.force_authenticate(user=self.director)
        response = client.get(f'/api/v1/editorial/{item.pk}/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['source_name'], 'Example News')
        self.assertEqual(data['source_url'], 'https://example.com/grant')
