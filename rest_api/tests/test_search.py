"""§50 site-wide grouped search (GET /api/v1/search/).

Pins: grouped public-only results, the member privacy floor (name /
role / LGA only, public-profile URL for office holders only, never
phone or email anywhere in the payload), empty/short queries, the
per-group limit cap, exclusion of unpublished campaigns and closed
opportunities, and a member-name search surfacing both the member
and news that mentions them.
"""
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from campaigns.models import Campaign
from core.models import CommunityInitiative, CommunityVoicePost, Opportunity
from editorial.tests.helpers import geo, make_user

URL = '/api/v1/search/'
GROUPS = ('newsroom', 'opportunities', 'community', 'pages', 'members')
CONTACT_KEYS = {'phone', 'email', 'contact', 'telephone', 'mobile',
                'whatsapp', 'official_email', 'reporter_phone'}


def all_keys(node):
    keys = set()
    if isinstance(node, dict):
        for key, value in node.items():
            keys.add(key)
            keys |= all_keys(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            keys |= all_keys(value)
    return keys


class SiteSearchTests(TestCase):
    def setUp(self):
        self.zone, self.lga, self.ward = geo()
        self.client = APIClient()
        self.author = make_user(
            'search_author', title='Director of Media & Communications',
            first_name='Editor', last_name='Person')
        # Member results are signed-in only (owner clarification);
        # the default client acts as a signed-in member.
        self.client.force_authenticate(self.author)

    # -- factories ---------------------------------------------------
    def make_article(self, title, slug, status='PUBLISHED', **kwargs):
        kwargs.setdefault('content', 'Article body text.')
        kwargs.setdefault('published_at', timezone.now())
        return Campaign.objects.create(
            author=self.author, title=title, slug=slug, status=status,
            **kwargs)

    def make_opportunity(self, title, slug, status='OPEN', **kwargs):
        kwargs.setdefault('provider', 'Test Provider')
        kwargs.setdefault('description', 'Opportunity description.')
        return Opportunity.objects.create(
            title=title, slug=slug, status=status, **kwargs)

    def make_member(self, username, first, last, **kwargs):
        kwargs.setdefault('role', 'GENERAL')
        user = make_user(username, first_name=first, last_name=last,
                         **kwargs)
        # Distinct contact values that must never leak into search.
        user.phone = '08031234567'
        user.email = f'{username}@private.example'
        user.save(update_fields=['phone', 'email'])
        return user

    def search(self, **params):
        response = self.client.get(URL, params)
        self.assertEqual(response.status_code, 200, response.content)
        return response

    # -- grouping ----------------------------------------------------
    def test_grouped_results_across_public_content(self):
        self.make_article('Harvest festival opens', 'harvest-festival')
        self.make_opportunity('Harvest Grant', 'harvest-grant')
        CommunityInitiative.objects.create(
            title='Harvest Project', category='PROJECT', status='ACTIVE',
            description='Community harvest work.',
            location_text='Birnin Kebbi', lga=self.lga)
        CommunityVoicePost.objects.create(
            title='Harvest voices', body='We need storage.',
            attribution='A farmer in Birnin Kebbi',
            source_url='https://example.com/post', category='AGRICULTURE',
            status='PUBLISHED', published_at=timezone.now(), lga=self.lga)
        self.make_member('harvest_member', 'Harvest', 'Member')

        data = self.search(q='harvest').data
        self.assertEqual(data['query'], 'harvest')
        self.assertEqual(set(data['groups']), set(GROUPS))
        self.assertEqual(set(data['totals']), set(GROUPS))
        self.assertEqual(
            [i['title'] for i in data['groups']['newsroom']],
            ['Harvest festival opens'])
        self.assertEqual(
            [i['title'] for i in data['groups']['opportunities']],
            ['Harvest Grant'])
        community_titles = [i['title'] for i in data['groups']['community']]
        self.assertIn('Harvest Project', community_titles)
        self.assertIn('Harvest voices', community_titles)
        self.assertEqual(
            [i['title'] for i in data['groups']['members']],
            ['Harvest Member'])
        for name in GROUPS:
            self.assertEqual(data['totals'][name],
                             len(data['groups'][name]), name)
            for item in data['groups'][name]:
                self.assertEqual(
                    set(item), {'title', 'url', 'subtitle', 'meta'})

    def test_static_pages_match_title_and_keywords(self):
        data = self.search(q='privacy').data
        pages = {i['title']: i['url'] for i in data['groups']['pages']}
        self.assertEqual(pages.get('Privacy Policy'), '/privacy/')

        data = self.search(q='scholarship').data
        pages = {i['title']: i['url'] for i in data['groups']['pages']}
        self.assertEqual(pages.get('Opportunities'), '/opportunities/')

    # -- member privacy floor ----------------------------------------
    def test_member_privacy_floor_no_contact_fields_anywhere(self):
        ordinary = self.make_member('amina_bello', 'Amina', 'Bello')
        office = self.make_member(
            'office_holder', 'Office', 'Holder',
            title='President', role='STATE')
        self.make_article(
            'Community meeting held', 'community-meeting',
            content='Amina Bello and Office Holder attended.')

        response = self.search(q='Bello')
        data = response.data
        members = data['groups']['members']
        self.assertEqual([m['title'] for m in members], ['Amina Bello'])
        member = members[0]
        self.assertEqual(set(member['meta']), {'role', 'lga', 'ward', 'address'})
        self.assertEqual(member['meta']['ward'], self.ward.name)
        self.assertEqual(member['meta']['address'], f'{self.ward.name} — {self.lga.name}')
        self.assertTrue(member['subtitle'].startswith(f'{self.ward.name} — {self.lga.name}'))
        self.assertEqual(member['meta']['lga'], self.lga.name)
        # Ordinary members have no public profile (Decision 4).
        self.assertIsNone(member['url'])

        # No contact keys, and no contact values, anywhere in the
        # whole payload — not just the members group.
        self.assertFalse(all_keys(data) & CONTACT_KEYS)
        body = response.content.decode()
        self.assertNotIn('08031234567', body)
        self.assertNotIn('@private.example', body)

        # Office holders link to their public profile.
        data = self.search(q='Office Holder').data
        holders = data['groups']['members']
        self.assertEqual([m['title'] for m in holders], ['Office Holder'])
        self.assertEqual(holders[0]['url'], f'/profile/{office.pk}/')
        self.assertEqual(holders[0]['meta']['role'], 'President')
        self.assertNotEqual(ordinary.pk, office.pk)

    def test_unverified_and_superuser_members_are_not_listed(self):
        self.make_member('pending_person', 'Pending', 'Surnamex',
                         status='PENDING')
        self.make_member('suspended_person', 'Suspended', 'Surnamex',
                         status='SUSPENDED')
        self.make_member('super_person', 'Super', 'Surnamex',
                         is_superuser=True, is_staff=True)
        self.make_member('verified_person', 'Verified', 'Surnamex')

        data = self.search(q='Surnamex').data
        self.assertEqual(
            [m['title'] for m in data['groups']['members']],
            ['Verified Surnamex'])
        self.assertEqual(data['totals']['members'], 1)

    # -- member name finds member + mentioning news -------------------
    def test_member_name_finds_member_and_news_mentioning_them(self):
        self.make_member('amina_bello2', 'Amina', 'Bello')
        self.make_article(
            'Youth meeting held in Jega', 'youth-meeting-jega',
            content='Speaking at the meeting, Amina Bello urged '
                    'young people to register.')
        self.make_article(
            'Unrelated story', 'unrelated-story',
            content='Nothing about the meeting here.')

        data = self.search(q='Amina Bello').data
        self.assertEqual(
            [m['title'] for m in data['groups']['members']],
            ['Amina Bello'])
        self.assertEqual(
            [i['title'] for i in data['groups']['newsroom']],
            ['Youth meeting held in Jega'])

        # Reversed word order still finds the member.
        data = self.search(q='Bello Amina').data
        self.assertEqual(
            [m['title'] for m in data['groups']['members']],
            ['Amina Bello'])

    # -- public-only exclusions ---------------------------------------
    def test_unpublished_campaign_and_closed_opportunity_excluded(self):
        self.make_article('Zebraprobe published', 'zebraprobe-published')
        for status in ('DRAFT', 'PENDING', 'REJECTED', 'ARCHIVED'):
            self.make_article(
                f'Zebraprobe {status.lower()}',
                f'zebraprobe-{status.lower()}', status=status)
        self.make_opportunity('Zebraprobe open', 'zebraprobe-open')
        self.make_opportunity(
            'Zebraprobe closing', 'zebraprobe-closing',
            status='CLOSING_SOON')
        self.make_opportunity(
            'Zebraprobe closed', 'zebraprobe-closed', status='CLOSED')
        CommunityVoicePost.objects.create(
            title='Zebraprobe draft voice', body='Draft words.',
            attribution='Someone', source_url='https://example.com/draft',
            category='COMMUNITY', status='DRAFT')

        data = self.search(q='zebraprobe').data
        self.assertEqual(
            [i['title'] for i in data['groups']['newsroom']],
            ['Zebraprobe published'])
        self.assertEqual(data['totals']['newsroom'], 1)
        opportunity_titles = {
            i['title'] for i in data['groups']['opportunities']}
        self.assertEqual(
            opportunity_titles,
            {'Zebraprobe open', 'Zebraprobe closing'})
        self.assertEqual(data['totals']['opportunities'], 2)
        self.assertEqual(data['groups']['community'], [])
        self.assertEqual(data['totals']['community'], 0)

    # -- query and limit handling --------------------------------------
    def test_empty_and_short_queries_return_empty_groups(self):
        self.make_article('Harvest festival opens', 'harvest-festival-2')
        for params in ({}, {'q': ''}, {'q': 'a'}, {'q': ' a '},
                       {'q': '  '}):
            data = self.search(**params).data
            self.assertEqual(set(data['groups']), set(GROUPS), params)
            for name in GROUPS:
                self.assertEqual(data['groups'][name], [], params)
                self.assertEqual(data['totals'][name], 0, params)

    def test_limit_respected_and_capped(self):
        for number in range(12):
            self.make_article(
                f'Limitprobe story {number}', f'limitprobe-{number}')

        data = self.search(q='limitprobe').data
        self.assertEqual(len(data['groups']['newsroom']), 5)
        self.assertEqual(data['totals']['newsroom'], 12)
        self.assertEqual(data['limit'], 5)

        data = self.search(q='limitprobe', limit=3).data
        self.assertEqual(len(data['groups']['newsroom']), 3)
        self.assertEqual(data['totals']['newsroom'], 12)

        data = self.search(q='limitprobe', limit=50).data
        self.assertEqual(len(data['groups']['newsroom']), 10)
        self.assertEqual(data['limit'], 10)
        self.assertEqual(data['totals']['newsroom'], 12)

        data = self.search(q='limitprobe', limit='not-a-number').data
        self.assertEqual(len(data['groups']['newsroom']), 5)
        self.assertEqual(data['limit'], 5)

    def test_search_is_read_only(self):
        response = self.client.post(URL, {'q': 'harvest'})
        self.assertEqual(response.status_code, 405)


    def test_anonymous_gets_no_members_group(self):
        self.make_member('amina_bello3', 'Amina', 'Bello')
        self.make_article(
            'Meeting notes', 'meeting-notes',
            content='Amina Bello spoke at the meeting.')
        anon = APIClient()
        response = anon.get(URL, {'q': 'Amina Bello'})
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertNotIn('members', data['groups'])
        self.assertNotIn('members', data['totals'])
        # Public groups still work for guests.
        self.assertEqual(
            [i['title'] for i in data['groups']['newsroom']],
            ['Meeting notes'])
        body = response.content.decode()
        self.assertNotIn('08031234567', body)
        self.assertNotIn('@private.example', body)
        # Short query as guest: no members group either.
        data = anon.get(URL, {'q': 'a'}).data
        self.assertNotIn('members', data['groups'])

    def test_signed_in_member_result_has_address_line(self):
        self.make_member('nassarawa_person', 'Nassarawa', 'Person')
        data = self.search(q='Nassarawa Person').data
        members = data['groups']['members']
        self.assertEqual(len(members), 1)
        expected = f'{self.ward.name} — {self.lga.name}'
        self.assertEqual(members[0]['meta']['address'], expected)
        self.assertIn(expected, members[0]['subtitle'])
        self.assertIn(members[0]['meta']['role'], members[0]['subtitle'])
