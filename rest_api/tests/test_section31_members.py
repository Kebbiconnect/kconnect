"""§31 Fixes 3+4 (owner, 1 Dec 2026): approval notifies the applicant
in-app, and dismiss/reject dismiss completely.

Before §31 the API dismiss action landed the member on SUSPENDED and
the members list still showed them. Now dismissal is its own terminal
status (record kept for audit, account inactive), dismissed and
rejected users are excluded from the members list, while a deliberate
suspend still shows as SUSPENDED in the list.
"""
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Notification
from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import User


class Section31MemberTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.zone = Zone.objects.create(name='S31 Zone')
        self.lga = LGA.objects.create(name='S31 LGA', zone=self.zone)
        self.ward = Ward.objects.create(name='S31 Ward', lga=self.lga)
        rd, _ = RoleDefinition.objects.get_or_create(
            tier='STATE', title='President', defaults={'seat_number': 1})
        self.president = User.objects.create_user(
            username='s31_president', password='<redacted>',
            email='pres@example.invalid', phone='s31-pres',
            role='STATE', status='VERIFIED', role_definition=rd,
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.member = User.objects.create_user(
            username='s31_member', password='<redacted>',
            email='mem@example.invalid', phone='s31-mem',
            role='GENERAL', status='VERIFIED',
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.applicant = User.objects.create_user(
            username='s31_applicant', password='<redacted>',
            email='app@example.invalid', phone='s31-app',
            role='GENERAL', status='PENDING',
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.client.force_authenticate(self.president)

    def _member_ids(self):
        response = self.client.get('/api/v1/members/')
        self.assertEqual(response.status_code, 200, response.content[:300])
        data = response.data
        rows = data['results'] if isinstance(data, dict) else data
        return [row['id'] for row in rows]

    def test_dismiss_is_terminal_and_leaves_the_members_list(self):
        self.assertIn(self.member.pk, self._member_ids())
        response = self.client.post(
            f'/api/v1/members/{self.member.pk}/administration/',
            {'action': 'dismiss', 'reason': 'Section 31 test dismissal'})
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.member.refresh_from_db()
        self.assertEqual(self.member.status, 'DISMISSED')
        self.assertFalse(self.member.is_active)
        self.assertNotIn(self.member.pk, self._member_ids())

    def test_suspend_stays_suspended_and_listed(self):
        response = self.client.post(
            f'/api/v1/members/{self.member.pk}/administration/',
            {'action': 'suspend', 'reason': 'Section 31 test suspension'})
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.member.refresh_from_db()
        self.assertEqual(self.member.status, 'SUSPENDED')
        self.assertIn(self.member.pk, self._member_ids())

    def test_approval_creates_in_app_notification(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                f'/api/v1/members/{self.applicant.pk}/decision/',
                {'decision': 'approve'})
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.applicant.refresh_from_db()
        self.assertEqual(self.applicant.status, 'VERIFIED')
        self.assertTrue(Notification.objects.filter(
            user=self.applicant, event='MEMBER_APPROVED').exists())

    def test_rejected_applicant_leaves_the_members_list(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                f'/api/v1/members/{self.applicant.pk}/decision/',
                {'decision': 'reject', 'reason': 'Section 31 test rejection'})
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.applicant.refresh_from_db()
        self.assertEqual(self.applicant.status, 'REJECTED')
        self.assertNotIn(self.applicant.pk, self._member_ids())
