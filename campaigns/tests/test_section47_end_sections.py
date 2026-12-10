"""§47 (owner, 9 Dec 2026): the four article end sections — What
happened, Where and when, Why it matters, Verification status — are
Campaign FIELDS, not body text. They are edited in four boxes at the
bottom of the article form, shown in a box below the article, exposed
by the API, and old articles that still carry them as a trailing
headed block in the body have them moved into the fields by migration
0011 (parser in campaigns/end_sections.py).
"""
import importlib

from django.apps import apps
from django.test import TestCase
from django.urls import reverse

from campaigns import end_sections
from campaigns.models import Campaign
from editorial.tests.helpers import make_user

backfill = importlib.import_module(
    'campaigns.migrations.0011_backfill_end_sections_s47')

FULL_CONTENT = (
    'First paragraph of the story.\n\nSecond paragraph.\n\n'
    '**What happened**\n\nThe governor announced a new grant scheme.\n\n'
    '**Where and when**\n\nBirnin Kebbi, on Monday 8 December 2026.\n\n'
    '**Why it matters**\n\nTraders in the central market will benefit.\n\n'
    '**Verification status**\n\nKPN confirmed the announcement with the ministry.\n\n'
    'Source: https://example.com/story')

FULL_BLOCKS = {'blocks': [
    {'type': 'paragraph', 'data': {'text': t}} for t in [
        'First paragraph of the story.', 'Second paragraph.',
        '<b>What happened</b>', 'The governor announced a new grant scheme.',
        '<b>Where and when</b>', 'Birnin Kebbi, on Monday 8 December 2026.',
        '<b>Why it matters</b>', 'Traders in the central market will benefit.',
        '<b>Verification status</b>',
        'KPN confirmed the announcement with the ministry.']]}

EXPECTED = {
    'what_happened': 'The governor announced a new grant scheme.',
    'where_and_when': 'Birnin Kebbi, on Monday 8 December 2026.',
    'why_it_matters': 'Traders in the central market will benefit.',
    'verification_note': 'KPN confirmed the announcement with the ministry.',
}


def make_article(author, slug, **kw):
    kw.setdefault('title', 'Section Story')
    kw.setdefault('content', 'Body text.')
    kw.setdefault('status', 'PUBLISHED')
    return Campaign.objects.create(author=author, slug=slug, **kw)


class ParserTests(TestCase):
    def test_full_block_in_content(self):
        sections, kept = end_sections.parse_content(FULL_CONTENT)
        self.assertEqual(sections, EXPECTED)
        self.assertEqual(
            kept,
            'First paragraph of the story.\n\nSecond paragraph.\n\n'
            'Source: https://example.com/story')

    def test_full_block_in_content_json(self):
        sections, kept = end_sections.parse_content_json(FULL_BLOCKS)
        self.assertEqual(sections, EXPECTED)
        self.assertEqual(len(kept['blocks']), 2)

    def test_inline_colon_headings_partial_block(self):
        body = ('Story text here.\n\n'
                'What happened: A fire gutted three shops.\n\n'
                'Verification status: The fire service confirmed it.')
        sections, kept = end_sections.parse_content(body)
        self.assertEqual(sections, {
            'what_happened': 'A fire gutted three shops.',
            'verification_note': 'The fire service confirmed it.'})
        self.assertEqual(kept, 'Story text here.')

    def test_heading_variants(self):
        body = ('Text.\n\nWHERE & WHEN:\n\nArgungu, on Tuesday.\n\n'
                'Why this matters: Farmers gain.\n\n'
                'Verification\n\nTwo sources confirmed.')
        sections, _kept = end_sections.parse_content(body)
        self.assertEqual(sections['where_and_when'], 'Argungu, on Tuesday.')
        self.assertEqual(sections['why_it_matters'], 'Farmers gain.')
        self.assertEqual(sections['verification_note'], 'Two sources confirmed.')

    def test_prose_mention_is_not_a_block(self):
        body = ('Residents described what happened in Jega yesterday as '
                'shocking.\n\nMore text follows here.')
        self.assertEqual(end_sections.parse_content(body), (None, None))

    def test_out_of_order_sections_rejected(self):
        body = ('Text.\n\n**Why it matters**\n\nBecause reasons.\n\n'
                '**What happened**\n\nSomething happened.')
        self.assertEqual(end_sections.parse_content(body), (None, None))

    def test_block_not_at_the_end_rejected(self):
        body = FULL_CONTENT + '\n\nOne more paragraph after the sections.'
        self.assertEqual(end_sections.parse_content(body), (None, None))

    def test_single_section_rejected(self):
        body = 'Text.\n\n**What happened**\n\nOnly one section here.'
        self.assertEqual(end_sections.parse_content(body), (None, None))


class ExtractRestoreTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s47_author', title='President',
                               tier='STATE', role='STATE')

    def test_extract_moves_sections_and_strips_both_stores(self):
        article = make_article(self.author, 's47-extract',
                               content=FULL_CONTENT, content_json=FULL_BLOCKS)
        self.assertTrue(end_sections.extract_end_sections(article))
        for field, text in EXPECTED.items():
            self.assertEqual(getattr(article, field), text)
        self.assertNotIn('What happened', article.content)
        self.assertEqual(len(article.content_json['blocks']), 2)

    def test_extract_leaves_plain_article_untouched(self):
        article = make_article(self.author, 's47-plain')
        self.assertFalse(end_sections.extract_end_sections(article))
        self.assertEqual(article.content, 'Body text.')
        self.assertEqual(article.what_happened, '')

    def test_extract_requires_the_two_stores_to_agree(self):
        other_blocks = {'blocks': [
            {'type': 'paragraph', 'data': {'text': t}} for t in [
                'First paragraph of the story.', 'Second paragraph.',
                '<b>What happened</b>', 'A DIFFERENT account of events.',
                '<b>Where and when</b>', 'Birnin Kebbi, on Monday 8 December 2026.',
                '<b>Why it matters</b>', 'Traders in the central market will benefit.',
                '<b>Verification status</b>',
                'KPN confirmed the announcement with the ministry.']]}
        article = make_article(self.author, 's47-disagree',
                               content=FULL_CONTENT, content_json=other_blocks)
        self.assertFalse(end_sections.extract_end_sections(article))
        self.assertEqual(article.content, FULL_CONTENT)
        self.assertEqual(article.what_happened, '')

    def test_restore_round_trip_preserves_all_text(self):
        article = make_article(self.author, 's47-restore',
                               content=FULL_CONTENT, content_json=FULL_BLOCKS)
        self.assertTrue(end_sections.extract_end_sections(article))
        self.assertTrue(end_sections.restore_end_sections(article))
        for field in EXPECTED:
            self.assertEqual(getattr(article, field), '')
        for text in EXPECTED.values():
            self.assertIn(text, article.content)
        self.assertIn('Source: https://example.com/story', article.content)
        block_texts = [b['data']['text'] for b in article.content_json['blocks']]
        for text in EXPECTED.values():
            self.assertIn(text, block_texts)


class BackfillMigrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s47_mig_author', title='President',
                               tier='STATE', role='STATE')

    def test_migration_moves_exactly_the_block_and_reverses(self):
        moved = make_article(self.author, 's47-mig-moved',
                             content=FULL_CONTENT, content_json=FULL_BLOCKS)
        plain = make_article(self.author, 's47-mig-plain')
        plain_content = plain.content
        backfill.forwards(apps, None)
        moved.refresh_from_db()
        plain.refresh_from_db()
        for field, text in EXPECTED.items():
            self.assertEqual(getattr(moved, field), text)
        self.assertNotIn('What happened', moved.content)
        self.assertEqual(plain.content, plain_content)
        self.assertEqual(plain.what_happened, '')
        backfill.backwards(apps, None)
        moved.refresh_from_db()
        for field in EXPECTED:
            self.assertEqual(getattr(moved, field), '')
        for text in EXPECTED.values():
            self.assertIn(text, moved.content)


class ArticleFormAndPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s47_writer', title='President',
                               tier='STATE', role='STATE')

    def test_write_form_has_the_four_boxes(self):
        self.client.force_login(self.author)
        response = self.client.get(reverse('campaigns:write_article'))
        self.assertEqual(response.status_code, 200)
        for name in ('what_happened', 'where_and_when', 'why_it_matters',
                     'verification_note'):
            self.assertContains(response, f'name="{name}"')
        self.assertContains(response, 'Verification status')

    def test_article_page_shows_box_only_when_filled(self):
        filled = make_article(self.author, 's47-filled', **EXPECTED)
        response = self.client.get(
            reverse('campaigns:article_detail', args=[filled.slug]))
        self.assertContains(response, 'kpn-article-end-sections')
        self.assertContains(response, 'The governor announced a new grant scheme.')
        self.assertContains(response, 'Verification status')
        empty = make_article(self.author, 's47-empty')
        response = self.client.get(
            reverse('campaigns:article_detail', args=[empty.slug]))
        self.assertNotContains(response, 'kpn-article-end-sections')

    def test_api_exposes_the_four_fields(self):
        article = make_article(self.author, 's47-api', **EXPECTED)
        response = self.client.get(f'/api/v1/newsroom/{article.slug}/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        for field, text in EXPECTED.items():
            self.assertEqual(data[field], text)
