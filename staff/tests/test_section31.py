"""§31 Fixes 3+4, website/staff side (owner, 1 Dec 2026).

Fix 3 — the Django admin "approve members" action used to write the
legacy invalid status 'APPROVED' and send nothing; it now lands the
applicant on VERIFIED and sends the same in-app notification (and
approval email) as the staff UI and app decision paths.
Fix 4 — the web dismiss flow now lands on DISMISSED (not SUSPENDED),
and dismissed users leave the staff member-management list.
"""
from django.contrib.admin.sites import AdminSite
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase
from django.urls import reverse

from core.models import Notification
from leadership.models import RoleDefinition
from staff.admin import UserAdmin, approve_members
from staff.models import User


def make_user(username, title=None, status='VERIFIED'):
    rd = None
    if title:
        rd, _ = RoleDefinition.objects.get_or_create(
            tier='STATE', title=title, defaults={'seat_number': 1})
    return User.objects.create_user(
        username=username, phone=username,
        email=f'{username}@example.invalid',
        role='STATE' if title else 'GENERAL', status=status,
        role_definition=rd)


def admin_request(user):
    request = RequestFactory().post('/admin/staff/user/')
    request.user = user
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


class AdminApproveMembersTests(TestCase):
    def test_admin_approval_verifies_and_notifies(self):
        approver = make_user('s31_admin_approver', 'President')
        applicant = make_user('s31_admin_applicant', status='PENDING')
        modeladmin = UserAdmin(User, AdminSite())
        with self.captureOnCommitCallbacks(execute=True):
            approve_members(modeladmin, admin_request(approver),
                            User.objects.filter(pk=applicant.pk))
        applicant.refresh_from_db()
        self.assertEqual(applicant.status, 'VERIFIED')
        self.assertEqual(applicant.approved_by, approver)
        self.assertIsNotNone(applicant.date_approved)
        self.assertTrue(Notification.objects.filter(
            user=applicant, event='MEMBER_APPROVED').exists())

    def test_admin_approval_skips_non_pending_users(self):
        approver = make_user('s31_admin_approver2', 'President')
        member = make_user('s31_admin_member')
        modeladmin = UserAdmin(User, AdminSite())
        approve_members(modeladmin, admin_request(approver),
                        User.objects.filter(pk=member.pk))
        member.refresh_from_db()
        self.assertEqual(member.status, 'VERIFIED')  # unchanged
        self.assertFalse(Notification.objects.filter(
            user=member, event='MEMBER_APPROVED').exists())


class WebDismissTests(TestCase):
    def test_web_dismiss_lands_on_dismissed_and_leaves_manage_list(self):
        president = make_user('s31_web_president', 'President')
        member = make_user('s31_web_member')
        self.client.force_login(president)
        response = self.client.post(
            reverse('staff:dismiss_member', args=[member.pk]),
            {'reason': 'Section 31 test dismissal'})
        self.assertEqual(response.status_code, 302)
        member.refresh_from_db()
        self.assertEqual(member.status, 'DISMISSED')
        self.assertFalse(member.is_active)
        listing = self.client.get(reverse('staff:manage_staff'))
        self.assertEqual(listing.status_code, 200)
        listed_ids = [row.pk for row in listing.context['staff']]
        self.assertNotIn(member.pk, listed_ids)
        self.assertIn(president.pk, listed_ids)
