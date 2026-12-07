"""§45 (owner decision, 7 Dec 2026): POLITICS added as a news category,
Government/Governance kept.

Politics = party, election and campaign stories. Government/Governance =
government work, policy and delivery. These tests pin: the category
exists in the one source list (campaigns.Campaign.CATEGORY_CHOICES), the
brain submit validation accepts it, the REST API filter returns only
Politics items, the web newsroom filter offers and applies it, and the
0009 retag data migration moves exactly its fixed list of story IDs —
and reverses cleanly.
"""
import importlib

from django.test import TestCase
from django.urls import reverse

from campaigns.models import Campaign
from editorial import brain
from editorial.tests.helpers import make_user

retag = importlib.import_module('campaigns.migrations.0009_retag_politics_s45')


def make_article(author, title, slug, category, status='PUBLISHED', **kw):
    kw.setdefault('content', 'Body text.')
    return Campaign.objects.create(
        author=author, title=title, slug=slug, category=category,
        status=status, **kw)


class PoliticsCategoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s45_author', title='President',
                               tier='STATE', role='STATE')

    def test_politics_exists_and_governance_kept(self):
        choices = dict(Campaign.CATEGORY_CHOICES)
        self.assertEqual(choices.get('POLITICS'), 'Politics')
        self.assertEqual(choices.get('GOVERNANCE'), 'Government & Governance')

    def test_brain_submit_validation_accepts_politics(self):
        self.assertEqual(brain._normalise_category('NEWS', 'Politics'),
                         'POLITICS')
        self.assertEqual(brain._normalise_category('NEWS', 'POLITICS'),
                         'POLITICS')
        # Governance still normalises as before.
        self.assertEqual(brain._normalise_category('NEWS', 'Government'),
                         'GOVERNANCE')

    def test_api_filter_returns_only_politics(self):
        make_article(self.author, 'Party Rally Story', 's45-rally',
                     'POLITICS')
        make_article(self.author, 'Budget Delivery Story', 's45-budget',
                     'GOVERNANCE')
        response = self.client.get('/api/v1/newsroom/',
                                   {'category': 'POLITICS'})
        self.assertEqual(response.status_code, 200)
        results = response.json()['results']
        self.assertEqual([r['slug'] for r in results], ['s45-rally'])
        self.assertEqual(results[0]['category'], 'POLITICS')
        self.assertEqual(results[0]['category_label'], 'Politics')

    def test_web_newsroom_filter_offers_and_applies_politics(self):
        make_article(self.author, 'Party Rally Story', 's45-rally-web',
                     'POLITICS')
        make_article(self.author, 'Budget Delivery Story', 's45-budget-web',
                     'GOVERNANCE')
        response = self.client.get(reverse('campaigns:newsroom'),
                                   {'category': 'POLITICS'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Politics')
        self.assertContains(response, 'Party Rally Story')
        self.assertNotContains(response, 'Budget Delivery Story')


class PoliticsRetagMigrationTests(TestCase):
    """The 0009 list is fixed and hand-classified; the migration must
    move exactly those IDs (guarded on each story's original category)
    and restore them on reversal."""

    @classmethod
    def setUpTestData(cls):
        cls.author = make_user('s45_mig_author', title='President',
                               tier='STATE', role='STATE')

    def _create(self, pk, category):
        return Campaign.objects.create(
            id=pk, author=self.author, title=f'Story {pk}',
            slug=f's45-mig-{pk}', category=category, status='PUBLISHED',
            content='Body text.')

    def test_retag_list_shape(self):
        self.assertEqual(len(retag.RETAG), 42)
        by_id = {pk: original for pk, original, _slug in retag.RETAG}
        # Clear party/election stories that were tagged Governance move.
        self.assertEqual(by_id[152], 'GOVERNANCE')   # APC rally / defections
        self.assertEqual(by_id[9], 'GOVERNANCE')     # APC reconciliation ctte
        # The four clear party stories found under other categories.
        self.assertEqual(by_id[134], 'SECURITY')
        self.assertEqual(by_id[76], 'WOMEN')
        self.assertEqual(by_id[68], 'AGRICULTURE')
        self.assertEqual(by_id[35], 'YOUTH')
        # Government-work stories are NOT in the list.
        self.assertNotIn(145, by_id)  # swearing-in of a commissioner
        self.assertNotIn(8, by_id)    # MTEF budget bill
        self.assertNotIn(127, by_id)  # achievements list (ambiguous — stays)

    def test_forwards_moves_exactly_the_list_and_reverses(self):
        from django.apps import apps
        self._create(152, 'GOVERNANCE')
        self._create(134, 'SECURITY')
        self._create(76, 'WOMEN')
        self._create(999901, 'GOVERNANCE')  # not listed — must not move
        self._create(150, 'HEALTH')         # listed ID, hand-recategorised
        retag.forwards(apps, None)
        self.assertEqual(Campaign.objects.get(pk=152).category, 'POLITICS')
        self.assertEqual(Campaign.objects.get(pk=134).category, 'POLITICS')
        self.assertEqual(Campaign.objects.get(pk=76).category, 'POLITICS')
        self.assertEqual(Campaign.objects.get(pk=999901).category,
                         'GOVERNANCE')
        # Guard: an editor's later manual category wins over the list.
        self.assertEqual(Campaign.objects.get(pk=150).category, 'HEALTH')
        retag.backwards(apps, None)
        self.assertEqual(Campaign.objects.get(pk=152).category, 'GOVERNANCE')
        self.assertEqual(Campaign.objects.get(pk=134).category, 'SECURITY')
        self.assertEqual(Campaign.objects.get(pk=76).category, 'WOMEN')
        self.assertEqual(Campaign.objects.get(pk=150).category, 'HEALTH')
