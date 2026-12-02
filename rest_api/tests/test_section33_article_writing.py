"""§33 (owner ruling, 2 Dec 2026): article writing is for the President
and the Director of Media & Communications only.

The API article create/update/submit endpoints are gated by the shared
WRITE_ARTICLES capability (leadership.capabilities), which §33 grants
to exactly those two titles. These tests prove refusal for other roles
and access for the two permitted ones. Local test data only.
"""
from django.test import TestCase
from rest_framework.test import APIClient

from leadership.models import LGA, RoleDefinition, Ward, Zone
from leadership.roles import ROLES_BY_TIER
from staff.models import User

CREATE_PAYLOAD = {'title': 'Section 33 story', 'content': 'Body text',
                  'category': 'GENERAL'}


def make_role_user(username, title):
    tier = next(t for t, roles in ROLES_BY_TIER.items() if title in roles)
    rd, _ = RoleDefinition.objects.get_or_create(
        tier=tier, title=title,
        defaults={'seat_number': ROLES_BY_TIER[tier].index(title) + 1})
    return User.objects.create_user(
        username=username, password='<redacted>', role=tier,
        status='VERIFIED', role_definition=rd)


class Section33ArticleWritingApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.president = make_role_user('s33_president', 'President')
        cls.media = make_role_user('s33_media', 'Director of Media & Communications')
        cls.gensec = make_role_user('s33_gensec', 'General Secretary')
        cls.lga_lead = make_role_user('s33_lga_lead', 'LGA Network Lead')
        cls.ward_officer = make_role_user('s33_ward_officer', 'Ward Communications Officer')
        zone = Zone.objects.create(name='S33 zone')
        lga = LGA.objects.create(name='S33 LGA', zone=zone)
        Ward.objects.create(name='S33 ward', lga=lga)
        cls.member = User.objects.create_user(
            username='s33_member', password='<redacted>',
            role='GENERAL', status='VERIFIED', zone=zone, lga=lga)

    def setUp(self):
        self.client = APIClient()

    def test_permitted_roles_can_create(self):
        for user in (self.president, self.media):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                r = self.client.post('/api/v1/articles/mine/',
                                     CREATE_PAYLOAD, format='json')
                self.assertEqual(r.status_code, 201, r.content[:300])

    def test_other_roles_are_refused_create(self):
        for user in (self.gensec, self.lga_lead, self.ward_officer, self.member):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                r = self.client.post('/api/v1/articles/mine/',
                                     CREATE_PAYLOAD, format='json')
                self.assertEqual(r.status_code, 403, r.content[:300])

    def test_write_capability_membership(self):
        from leadership.capabilities import capabilities_for
        self.assertIn('WRITE_ARTICLES', capabilities_for(self.president))
        self.assertIn('WRITE_ARTICLES', capabilities_for(self.media))
        for user in (self.gensec, self.lga_lead, self.ward_officer, self.member):
            self.assertNotIn('WRITE_ARTICLES', capabilities_for(user))
        # Review is a separate capability and is unchanged by §33: the
        # General Secretary and Assistant Media Director still review.
        self.assertIn('REVIEW_ARTICLES', capabilities_for(self.gensec))
