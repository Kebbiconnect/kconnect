"""§48 (owner, 10 Dec 2026): Source name + Source link boxes on the
CMS article write/edit form. The form previously had no source box,
so a form-written article went out with empty source_name/source_url
and no Source button in public view (live article id 220). The
Campaign fields already existed (v2.4.4) — this is form/API wiring.
"""
import json

from django.test import TestCase
from django.urls import reverse

from campaigns.forms import ArticleForm
from campaigns.models import Campaign
from editorial.tests.helpers import make_user


def make_article(author, slug, **kw):
    kw.setdefault('title', 'Source Story')
    kw.setdefault('content', 'Body text.')
    kw.setdefault('status', 'PUBLISHED')
    return Campaign.objects.create(author=author, slug=slug, **kw)


class ArticleFormSourceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s48_writer', title='President',
                               tier='STATE', role='STATE')

    def test_form_has_source_boxes(self):
        form = ArticleForm()
        self.assertIn('source_name', form.fields)
        self.assertIn('source_url', form.fields)
        self.assertEqual(form.fields['source_name'].label, 'Source name')
        self.assertEqual(form.fields['source_url'].label, 'Source link')

    def test_write_form_page_renders_source_boxes(self):
        self.client.force_login(self.author)
        response = self.client.get(reverse('campaigns:write_article'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="source_name"')
        self.assertContains(response, 'name="source_url"')
        self.assertContains(response, 'Source name')
        self.assertContains(response, 'Source link')

    def test_form_saves_source_fields(self):
        form = ArticleForm(data={
            'title': 'Form Source Story',
            'category': 'GOVERNANCE',
            'verification_status': 'DEVELOPING',
            'reporter_credit': 'KPN_EDITORIAL',
            'source_name': 'Punch Newspapers',
            'source_url': 'https://punchng.com/form-source-story/',
        })
        self.assertTrue(form.is_valid(), form.errors)
        article = form.save(commit=False)
        article.author = self.author
        article.save()
        article.refresh_from_db()
        self.assertEqual(article.source_name, 'Punch Newspapers')
        self.assertEqual(article.source_url,
                         'https://punchng.com/form-source-story/')

    def test_form_rejects_invalid_source_link(self):
        form = ArticleForm(data={
            'title': 'Bad Link Story',
            'category': 'GOVERNANCE',
            'verification_status': 'DEVELOPING',
            'reporter_credit': 'KPN_EDITORIAL',
            'source_url': 'not a url at all',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('source_url', form.errors)

    def test_edit_form_prefills_and_updates_source(self):
        article = make_article(
            self.author, 's48-edit', source_name='Old Source',
            source_url='https://example.com/old')
        form = ArticleForm(instance=article)
        self.assertEqual(form['source_name'].value(), 'Old Source')
        self.assertEqual(form['source_url'].value(),
                         'https://example.com/old')
        form = ArticleForm(data={
            'title': article.title,
            'category': article.category,
            'verification_status': article.verification_status,
            'reporter_credit': article.reporter_credit,
            'source_name': 'Daily Trust',
            'source_url': 'https://dailytrust.com/story/',
        }, instance=article)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        article.refresh_from_db()
        self.assertEqual(article.source_name, 'Daily Trust')
        self.assertEqual(article.source_url,
                         'https://dailytrust.com/story/')


class ArticlePageSourceButtonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s48_page_author', title='President',
                               tier='STATE', role='STATE')

    def test_button_shows_when_source_set(self):
        article = make_article(
            self.author, 's48-with-source', source_name='Punch Newspapers',
            source_url='https://punchng.com/story/')
        response = self.client.get(
            reverse('campaigns:article_detail', args=[article.slug]))
        self.assertContains(response, 'Source: Punch Newspapers')
        self.assertContains(response, 'href="https://punchng.com/story/"')

    def test_no_button_without_source(self):
        article = make_article(self.author, 's48-no-source')
        response = self.client.get(
            reverse('campaigns:article_detail', args=[article.slug]))
        self.assertNotContains(response, '>Sources<')
        self.assertNotContains(response, 'Source:')


class ArticleWriteApiSourceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s48_api_writer', title='President',
                               tier='STATE', role='STATE')

    def test_create_and_update_accept_source_fields(self):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user=self.author)
        response = client.post('/api/v1/articles/mine/', data=json.dumps({
            'title': 'API Source Story', 'category': 'GOVERNANCE',
            'content': 'Body.',
            'source_name': 'The Nation',
            'source_url': 'https://thenationonlineng.net/story/',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()
        self.assertEqual(data['source_name'], 'The Nation')
        self.assertEqual(data['source_url'],
                         'https://thenationonlineng.net/story/')
        response = client.patch(
            f"/api/v1/articles/mine/{data['id']}/", data=json.dumps({
                'source_name': 'Leadership',
                'source_url': 'https://leadership.ng/story/',
            }), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        article = Campaign.objects.get(pk=data['id'])
        self.assertEqual(article.source_name, 'Leadership')
        self.assertEqual(article.source_url, 'https://leadership.ng/story/')
