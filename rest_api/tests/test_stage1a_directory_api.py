"""§32 Stage 1A: W-04 Decision 3 on the REST member endpoints and
A-01 contact stripping in API serializers."""
from django.test import TestCase
from rest_framework.test import APIClient

from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import MemberExportLog, User


class DirectoryApiFixtures(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.zone_a = Zone.objects.create(name='API Zone A')
        self.zone_b = Zone.objects.create(name='API Zone B')
        self.lga_a = LGA.objects.create(name='API LGA A', zone=self.zone_a)
        self.lga_b = LGA.objects.create(name='API LGA B', zone=self.zone_b)
        self.ward_a = Ward.objects.create(name='API Ward A', lga=self.lga_a)
        self.ward_b = Ward.objects.create(name='API Ward B', lga=self.lga_b)
        self.roles = {}
        for title, tier, seat in (
                ('President', 'STATE', 1),
                ('Director of Media & Communications', 'STATE', 18),
                ('Director of Community Engagement', 'STATE', 9),
                ('LGA Network Lead', 'LGA', 1)):
            self.roles[title] = RoleDefinition.objects.create(
                title=title, tier=tier, seat_number=seat)

    def make_user(self, username, title=None, tier='STATE', zone=None,
                  lga=None, ward=None, **kwargs):
        kwargs.setdefault('password', 'api-pass')
        kwargs.setdefault('phone', f'phone-{username}')
        kwargs.setdefault('email', f'{username}@example.invalid')
        return User.objects.create_user(
            username=username, role=tier, status='VERIFIED',
            role_definition=self.roles[title] if title else None,
            zone=zone or self.zone_a, lga=lga or self.lga_a,
            ward=ward or self.ward_a, **kwargs)

    def rows(self, response):
        data = response.data
        return data['results'] if isinstance(data, dict) else data


class MemberListDirectoryTests(DirectoryApiFixtures):
    def setUp(self):
        super().setUp()
        self.president = self.make_user('api_president', 'President')
        self.media = self.make_user(
            'api_media', 'Director of Media & Communications')
        self.lga_lead = self.make_user('api_lgalead', 'LGA Network Lead',
                                       'LGA')
        self.member_a = self.make_user('api_member_a', None, 'GENERAL',
                                       first_name='Alpha', last_name='Aaa')
        self.member_b = self.make_user(
            'api_member_b', None, 'GENERAL', zone=self.zone_b,
            lga=self.lga_b, ward=self.ward_b,
            first_name='Beta', last_name='Bbb')

    def test_lga_leader_list_and_search_stay_in_own_lga(self):
        self.client.force_authenticate(self.lga_lead)
        response = self.client.get('/api/v1/members/')
        self.assertEqual(response.status_code, 200)
        ids = [row['id'] for row in self.rows(response)]
        self.assertIn(self.member_a.pk, ids)
        self.assertNotIn(self.member_b.pk, ids)
        response = self.client.get('/api/v1/members/', {'search': 'Beta'})
        self.assertEqual(
            [row['id'] for row in self.rows(response)], [])
        response = self.client.get(
            '/api/v1/members/', {'lga': self.lga_b.pk})
        self.assertEqual(
            [row['id'] for row in self.rows(response)], [])

    def test_lga_leader_detail_of_other_area_member_is_404(self):
        self.client.force_authenticate(self.lga_lead)
        response = self.client.get(f'/api/v1/members/{self.member_b.pk}/')
        self.assertEqual(response.status_code, 404)
        response = self.client.get(f'/api/v1/members/{self.member_a.pk}/')
        self.assertEqual(response.status_code, 200)

    def test_media_director_gets_no_directory(self):
        self.client.force_authenticate(self.media)
        response = self.client.get('/api/v1/members/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.rows(response), [])
        response = self.client.get(f'/api/v1/members/{self.member_a.pk}/')
        self.assertEqual(response.status_code, 404)

    def test_president_sees_all_with_contacts(self):
        self.client.force_authenticate(self.president)
        response = self.client.get('/api/v1/members/')
        self.assertEqual(response.status_code, 200)
        by_id = {row['id']: row for row in self.rows(response)}
        self.assertIn(self.member_b.pk, by_id)
        self.assertEqual(by_id[self.member_a.pk]['email'],
                         'api_member_a@example.invalid')
        self.assertEqual(by_id[self.member_a.pk]['phone'],
                         'phone-api_member_a')

    def test_area_leader_sees_contacts_only_in_own_area(self):
        self.client.force_authenticate(self.lga_lead)
        response = self.client.get(f'/api/v1/members/{self.member_a.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['phone'], 'phone-api_member_a')
        self.assertEqual(response.data['email'],
                         'api_member_a@example.invalid')


class SerializerContactTests(DirectoryApiFixtures):
    def test_member_serializer_strips_contacts_for_unrelated_viewer(self):
        from rest_framework.test import APIRequestFactory
        from rest_api.serializers import MemberSerializer
        viewer = self.make_user('api_viewer_pr', None, 'GENERAL')
        member = self.make_user('api_target', None, 'GENERAL')
        request = APIRequestFactory().get('/')
        request.user = viewer
        data = MemberSerializer(member, context={'request': request}).data
        self.assertNotIn('email', data)
        self.assertNotIn('phone', data)

    def test_member_serializer_keeps_contacts_for_self(self):
        from rest_framework.test import APIRequestFactory
        from rest_api.serializers import MemberSerializer
        member = self.make_user('api_self', None, 'GENERAL')
        request = APIRequestFactory().get('/')
        request.user = member
        data = MemberSerializer(member, context={'request': request}).data
        self.assertEqual(data['email'], 'api_self@example.invalid')
        self.assertEqual(data['phone'], 'phone-api_self')

    def test_user_serializer_strips_contacts_for_other_users(self):
        from rest_framework.test import APIRequestFactory
        from rest_api.serializers import UserSerializer
        viewer = self.make_user('api_us_viewer', 'President')
        member = self.make_user('api_us_target', None, 'GENERAL')
        request = APIRequestFactory().get('/')
        request.user = member
        data = UserSerializer(viewer, context={'request': request}).data
        self.assertNotIn('email', data)
        self.assertNotIn('phone', data)
        request.user = viewer
        data = UserSerializer(viewer, context={'request': request}).data
        self.assertEqual(data['email'], 'api_us_viewer@example.invalid')


class ExportApiTests(DirectoryApiFixtures):
    def setUp(self):
        super().setUp()
        self.president = self.make_user('api_exp_president', 'President')
        self.media = self.make_user(
            'api_exp_media', 'Director of Media & Communications')
        self.engagement = self.make_user(
            'api_exp_engagement', 'Director of Community Engagement')
        self.member = self.make_user('api_exp_member', None, 'GENERAL')

    def test_member_export_view_president_only_and_logged(self):
        self.client.force_authenticate(self.media)
        response = self.client.get('/api/v1/members/export/csv/')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(MemberExportLog.objects.count(), 0)

        self.client.force_authenticate(self.president)
        response = self.client.get('/api/v1/members/export/csv/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MemberExportLog.objects.count(), 1)

    def test_mobilization_export_president_only_and_logged(self):
        self.client.force_authenticate(self.engagement)
        response = self.client.get('/api/v1/members/mobilization/export/csv/')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(MemberExportLog.objects.count(), 0)

        self.client.force_authenticate(self.president)
        response = self.client.get('/api/v1/members/mobilization/export/csv/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MemberExportLog.objects.count(), 1)

    def test_media_director_cannot_use_mobilization_list(self):
        self.client.force_authenticate(self.media)
        response = self.client.get('/api/v1/members/mobilization/')
        self.assertEqual(response.status_code, 403)
