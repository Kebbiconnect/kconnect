"""§40 Member Voice Task — REST API (owner, 6 Dec 2026).

Create is Director of Media only; the payload carries the task's
action set; completion is 1 point for every action set; Highest
Engagers enforces the 5 point minimum; the overview is scoped to
the viewer's area; performance is ICT Admin only.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken
from django.test import TestCase

from core.models import VoiceCompletion, VoiceTask
from core.services import voice_tasks as svc
from editorial.tests.helpers import general_member, make_user, media_director
from leadership.models import LGA, Ward, Zone


def auth(client, user):
    client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(AccessToken.for_user(user)))
    return client


def make_task(creator, actions=None, title='API task'):
    return VoiceTask.objects.create(
        title=title, post_url='https://www.facebook.com/kpn/posts/9',
        actions=actions if actions is not None else ['SHARE'],
        closes_at=timezone.now() + timedelta(days=3), created_by=creator)


class VoiceTaskApiTests(TestCase):
    def setUp(self):
        self.director = media_director('api_director')
        self.member = general_member('api_member')
        self.president = make_user('api_president', title='President')

    def test_list_requires_verified_member(self):
        response = APIClient().get('/api/v1/voice-tasks/')
        self.assertIn(response.status_code, (401, 403))

    def test_create_forbidden_for_member_and_president(self):
        payload = {'title': 'X', 'post_url': 'https://www.facebook.com/kpn/posts/1',
                   'actions': ['SHARE'],
                   'closes_at': (timezone.now() + timedelta(days=2)).isoformat()}
        for user in (self.member, self.president):
            response = auth(APIClient(), user).post(
                '/api/v1/voice-tasks/', payload, format='json')
            self.assertEqual(response.status_code, 403, user.username)
        self.assertEqual(VoiceTask.objects.count(), 0)

    def test_create_by_director_carries_action_set(self):
        payload = {'title': 'Carry it', 'post_url': 'https://www.facebook.com/kpn/posts/2',
                   'actions': ['SHARE', 'LIKE'],
                   'closes_at': (timezone.now() + timedelta(days=2)).isoformat()}
        response = auth(APIClient(), self.director).post(
            '/api/v1/voice-tasks/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        keys = [a['key'] for a in response.data['actions']]
        self.assertEqual(keys, ['SHARE', 'LIKE'])

    def test_create_rejects_three_actions(self):
        payload = {'title': 'X', 'post_url': 'https://www.facebook.com/kpn/posts/1',
                   'actions': ['SHARE', 'COMMENT', 'LIKE'],
                   'closes_at': (timezone.now() + timedelta(days=2)).isoformat()}
        response = auth(APIClient(), self.director).post(
            '/api/v1/voice-tasks/', payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(VoiceTask.objects.count(), 0)

    def test_completion_flow_for_each_action_set(self):
        for actions in (['SHARE'], ['COMMENT'], ['SHARE', 'COMMENT'],
                        ['SHARE', 'LIKE']):
            task = make_task(self.director, actions=actions,
                             title=f'T {actions}')
            response = auth(APIClient(), self.member).post(
                f'/api/v1/voice-tasks/{task.pk}/complete/')
            self.assertEqual(response.status_code, 200, actions)
            self.assertTrue(response.data['completed'])
        self.assertEqual(svc.points_for(self.member), 4)

    def test_my_summary_and_engagers_minimum(self):
        tasks = [make_task(self.director, title=f'S{i}') for i in range(5)]
        for task in tasks:
            svc.complete_task(self.member, task)
        client = auth(APIClient(), self.member)
        summary = client.get('/api/v1/voice-tasks/my-summary/')
        self.assertEqual(summary.data['points'], 5)
        self.assertEqual(summary.data['rank'], 1)
        engagers = client.get('/api/v1/voice-tasks/engagers/')
        self.assertEqual([r['user_id'] for r in engagers.data],
                         [self.member.pk])


class VoiceTaskOverviewApiTests(TestCase):
    def setUp(self):
        self.director = media_director('ov_director')
        self.task = make_task(self.director)
        zone = Zone.objects.create(name='OV Zone')
        lga = LGA.objects.create(name='OV LGA', zone=zone)
        ward_a = Ward.objects.create(name='OV Ward A', lga=lga)
        ward_b = Ward.objects.create(name='OV Ward B', lga=lga)
        self.ward_lead = make_user(
            'ov_ward_lead', title='Ward Community Lead', tier='WARD',
            role='WARD')
        self.ward_lead.ward = ward_a
        self.ward_lead.lga = lga
        self.ward_lead.zone = zone
        self.ward_lead.save()
        self.member_a = general_member('ov_member_a')
        self.member_a.ward = ward_a
        self.member_a.lga = lga
        self.member_a.zone = zone
        self.member_a.save()
        self.member_b = general_member('ov_member_b')
        self.member_b.ward = ward_b
        self.member_b.lga = lga
        self.member_b.zone = zone
        self.member_b.save()
        svc.complete_task(self.member_a, self.task)

    def test_ward_leader_sees_only_his_ward(self):
        response = auth(APIClient(), self.ward_lead).get(
            '/api/v1/voice-tasks/overview/', {'task': self.task.pk})
        self.assertEqual(response.status_code, 200)
        ids = [r['user_id'] for r in response.data['members']]
        self.assertIn(self.member_a.pk, ids)
        self.assertNotIn(self.member_b.pk, ids)
        row = [r for r in response.data['members']
               if r['user_id'] == self.member_a.pk][0]
        self.assertTrue(row['completed'])

    def test_plain_member_cannot_open_overview(self):
        response = auth(APIClient(), self.member_a).get(
            '/api/v1/voice-tasks/overview/')
        self.assertEqual(response.status_code, 403)

    def test_invalidate_within_scope_and_not_outside(self):
        response = auth(APIClient(), self.ward_lead).post(
            f'/api/v1/voice-tasks/{self.task.pk}/invalidate/',
            {'user_id': self.member_a.pk}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(svc.points_for(self.member_a), 0)
        # member_b is outside the ward leader's scope.
        svc.complete_task(self.member_b, self.task)
        response = auth(APIClient(), self.ward_lead).post(
            f'/api/v1/voice-tasks/{self.task.pk}/invalidate/',
            {'user_id': self.member_b.pk}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(svc.points_for(self.member_b), 1)

    def test_performance_endpoints_are_ict_admin_only(self):
        for url in ('/api/v1/voice-tasks/performance/lgas/',
                    '/api/v1/voice-tasks/performance/members/'):
            response = auth(APIClient(), self.member_a).get(url)
            self.assertEqual(response.status_code, 403, url)
        # The assigned ICT Admin holder can open them.
        from core.models import IctAdminAssignment
        assignment, _ = IctAdminAssignment.objects.get_or_create(pk=1)
        assignment.user = self.director
        assignment.save()
        response = auth(APIClient(), self.director).get(
            '/api/v1/voice-tasks/performance/lgas/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(r['lga'] == 'OV LGA' for r in response.data))
