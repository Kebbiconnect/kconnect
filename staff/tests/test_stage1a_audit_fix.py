"""§32 Stage 1A (owner, 1 Dec 2026): W-01 profile location lock,
W-03 Decision 1 role powers, W-04 Decision 3 member directory."""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from leadership.capabilities import capabilities_for
from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import MemberExportLog, User


def make_role(title, tier, seat):
    return RoleDefinition.objects.create(title=title, tier=tier, seat_number=seat)


class Stage1AFixtures(TestCase):
    def setUp(self):
        self.zone_a = Zone.objects.create(name='S1A Zone A')
        self.zone_b = Zone.objects.create(name='S1A Zone B')
        self.lga_a = LGA.objects.create(name='S1A LGA A', zone=self.zone_a)
        self.lga_b = LGA.objects.create(name='S1A LGA B', zone=self.zone_b)
        self.ward_a = Ward.objects.create(name='S1A Ward A', lga=self.lga_a)
        self.ward_b = Ward.objects.create(name='S1A Ward B', lga=self.lga_b)
        self.roles = {
            'President': make_role('President', 'STATE', 1),
            'Vice President': make_role('Vice President', 'STATE', 2),
            'General Secretary': make_role('General Secretary', 'STATE', 3),
            'Director of Media & Communications': make_role(
                'Director of Media & Communications', 'STATE', 18),
            'Director of Finance': make_role('Director of Finance', 'STATE', 7),
            'Finance Operations Officer': make_role(
                'Finance Operations Officer', 'STATE', 8),
            'Director of Community Engagement': make_role(
                'Director of Community Engagement', 'STATE', 9),
            'LGA Network Lead': make_role('LGA Network Lead', 'LGA', 1),
            'Ward Community Lead': make_role('Ward Community Lead', 'WARD', 1),
        }

    def make_user(self, username, title=None, tier='STATE', zone=None,
                  lga=None, ward=None, **kwargs):
        kwargs.setdefault('password', 's1a-pass')
        kwargs.setdefault('phone', username[:20])
        kwargs.setdefault('email', f'{username}@example.invalid')
        return User.objects.create_user(
            username=username, role=tier, status='VERIFIED',
            role_definition=self.roles[title] if title else None,
            zone=zone or self.zone_a, lga=lga or self.lga_a,
            ward=ward or self.ward_a, **kwargs)


class ProfileLocationLockTests(Stage1AFixtures):
    """W-01: forged profile POSTs cannot move location or username."""

    def setUp(self):
        super().setUp()
        self.user = self.make_user('s1a_leader', 'LGA Network Lead', 'LGA')
        self.client.force_login(self.user)

    def test_forged_post_cannot_change_username_or_location(self):
        response = self.client.post(reverse('staff:profile'), {
            'username': 's1a_hijacked',
            'first_name': 'Still', 'last_name': 'Leader',
            'email': 'leader@example.invalid', 'phone': '08030000001',
            'bio': 'Updated bio', 'gender': 'M',
            'zone': self.zone_b.pk, 'lga': self.lga_b.pk,
            'ward': self.ward_b.pk,
        })
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, 's1a_leader')
        self.assertEqual(self.user.zone_id, self.zone_a.pk)
        self.assertEqual(self.user.lga_id, self.lga_a.pk)
        self.assertEqual(self.user.ward_id, self.ward_a.pk)
        # The legitimate editable fields did update.
        self.assertEqual(self.user.bio, 'Updated bio')
        self.assertEqual(self.user.first_name, 'Still')

    def test_profile_page_shows_username_and_location_read_only(self):
        response = self.client.get(reverse('staff:profile'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('name="username"', html)
        self.assertNotIn('name="zone"', html)
        self.assertNotIn('name="lga"', html)
        self.assertNotIn('name="ward"', html)
        self.assertIn('S1A Zone A', html)
        self.assertIn('S1A LGA A', html)

    def test_invalid_email_redisplays_friendly_error_and_saves_nothing(self):
        response = self.client.post(reverse('staff:profile'), {
            'first_name': 'Still', 'last_name': 'Leader',
            'email': 'not-an-email', 'phone': '08030000001',
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 's1a_leader@example.invalid')
        self.assertContains(response, 'Enter a valid email address')

    def test_error_path_never_shows_raw_exception_text(self):
        with patch('staff.forms.ProfileForm.save',
                   side_effect=RuntimeError('RAW-DB-SECRET-MARKER')):
            response = self.client.post(reverse('staff:profile'), {
                'first_name': 'Still', 'last_name': 'Leader',
                'email': 'leader@example.invalid', 'phone': '08030000001',
            }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'RAW-DB-SECRET-MARKER')
        self.assertContains(response, 'could not be updated')


class CapabilityTableTests(Stage1AFixtures):
    """W-03 / Decision 1: the capability table for key roles."""

    def caps(self, title, tier='STATE'):
        user = self.make_user(f"s1a_{title.replace(' ', '_').lower()[:30]}",
                              title, tier)
        return set(capabilities_for(user))

    def test_president(self):
        caps = self.caps('President')
        for kept in ('STAFF_ADMIN', 'DECIDE_DISCIPLINE', 'EXPORT_MEMBERS',
                     'REVIEW_ARTICLES', 'VIEW_FINANCE', 'VIEW_SECURITY_DESK'):
            self.assertIn(kept, caps)
        for removed in ('RECORD_DONATION', 'VERIFY_DONATION',
                        'RECORD_EXPENSE', 'MANAGE_FINANCIAL_REPORTS'):
            self.assertNotIn(removed, caps)

    def test_media_director(self):
        caps = self.caps('Director of Media & Communications')
        for kept in ('REVIEW_ARTICLES', 'ALL_ARTICLES', 'UPLOAD_MEDIA',
                     'REVIEW_MEDIA', 'MANAGE_HUBS', 'MANAGE_PATRONS',
                     'MANAGE_REPORTERS', 'REVIEW_COMMUNITY_REPORTS',
                     'EXPORT_MEMBERS', 'MANAGE_STORY_RECORDS',
                     'VIEW_INTELLIGENCE', 'REVIEW_INTELLIGENCE',
                     'VERIFY_INTELLIGENCE', 'APPROVE_INTELLIGENCE',
                     'MANAGE_SOURCES', 'MANAGE_PROJECTS', 'VERIFY_PROJECTS',
                     'VIEW_SECURITY_DESK',
                     'HANDLE_SECURITY_ALERTS', 'APPROVE_SENSITIVE'):
            self.assertIn(kept, caps)
        for removed in ('DECIDE_DISCIPLINE', 'STAFF_ADMIN',
                        'RECORD_DONATION', 'VERIFY_DONATION',
                        'RECORD_EXPENSE', 'MANAGE_FINANCIAL_REPORTS',
                        'VIEW_FINANCE', 'SUBMIT_REPORTS',
                        'MANAGE_AUDIT_REPORTS'):
            self.assertNotIn(removed, caps)

    def test_director_of_finance(self):
        caps = self.caps('Director of Finance')
        for kept in ('RECORD_DONATION', 'VERIFY_DONATION', 'VIEW_FINANCE'):
            self.assertIn(kept, caps)
        for removed in ('RECORD_EXPENSE', 'MANAGE_FINANCIAL_REPORTS',
                        'STAFF_ADMIN', 'EXPORT_MEMBERS'):
            self.assertNotIn(removed, caps)

    def test_finance_operations_officer(self):
        caps = self.caps('Finance Operations Officer')
        for kept in ('RECORD_EXPENSE', 'MANAGE_FINANCIAL_REPORTS',
                     'VIEW_FINANCE'):
            self.assertIn(kept, caps)
        for removed in ('RECORD_DONATION', 'VERIFY_DONATION',
                        'STAFF_ADMIN', 'EXPORT_MEMBERS'):
            self.assertNotIn(removed, caps)

    def test_ward_leader(self):
        caps = self.caps('Ward Community Lead', 'WARD')
        for kept in ('MANAGE_WARD_MEETINGS', 'SUBMIT_REPORTS',
                     'VIEW_MEMBERS'):
            self.assertIn(kept, caps)
        for removed in ('VIEW_FINANCE', 'EXPORT_MEMBERS', 'STAFF_ADMIN',
                        'DECIDE_DISCIPLINE', 'RECORD_DONATION'):
            self.assertNotIn(removed, caps)


class FinanceAndGovernanceViewTests(Stage1AFixtures):
    """W-03: the President and Media Director are refused on finance
    writing views; the Media Director is refused on governance views."""

    def setUp(self):
        super().setUp()
        self.president = self.make_user('s1a_president', 'President')
        self.media = self.make_user('s1a_media',
                                    'Director of Media & Communications')
        self.finance = self.make_user('s1a_finance', 'Director of Finance')
        self.member = self.make_user('s1a_member', None, 'GENERAL')

    def test_president_refused_on_finance_writing_views(self):
        self.client.force_login(self.president)
        for name in ('donations:add_donation', 'donations:add_expense',
                     'donations:create_financial_report',
                     'donations:financial_reports',
                     'donations:treasurer_donations'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)

    def test_media_director_refused_on_finance_writing_views(self):
        self.client.force_login(self.media)
        for name in ('donations:add_donation', 'donations:add_expense',
                     'donations:create_financial_report'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)

    def test_finance_titles_pass_their_views(self):
        self.client.force_login(self.finance)
        self.assertEqual(
            self.client.get(reverse('donations:add_donation')).status_code,
            200)
        finops = self.make_user('s1a_finops', 'Finance Operations Officer')
        self.client.force_login(finops)
        self.assertEqual(
            self.client.get(reverse('donations:add_expense')).status_code,
            200)

    def test_media_director_refused_on_governance_views(self):
        self.client.force_login(self.media)
        for name in ('staff:promote_member', 'staff:demote_member',
                     'staff:dismiss_member', 'staff:suspend_member',
                     'staff:reinstate_member', 'staff:edit_member_role'):
            response = self.client.get(reverse(name, args=[self.member.pk]))
            self.assertEqual(response.status_code, 302, name)
        response = self.client.get(reverse('staff:swap_positions'))
        self.assertEqual(response.status_code, 302)

    def test_president_passes_governance_views(self):
        self.client.force_login(self.president)
        response = self.client.get(
            reverse('staff:promote_member', args=[self.member.pk]))
        self.assertEqual(response.status_code, 200)


class DirectoryAccessTests(Stage1AFixtures):
    """W-04 / Decision 3: web directory, export and pagination."""

    def setUp(self):
        super().setUp()
        self.president = self.make_user('s1a_dir_president', 'President')
        self.secretary = self.make_user('s1a_dir_secretary',
                                        'General Secretary')
        self.media = self.make_user('s1a_dir_media',
                                    'Director of Media & Communications')
        self.lga_lead = self.make_user(
            's1a_dir_lgalead', 'LGA Network Lead', 'LGA')
        self.member_a = self.make_user('s1a_dir_member_a', None, 'GENERAL',
                                       first_name='Alpha', last_name='Aaa')
        self.member_b = self.make_user(
            's1a_dir_member_b', None, 'GENERAL', zone=self.zone_b,
            lga=self.lga_b, ward=self.ward_b,
            first_name='Beta', last_name='Bbb')

    def test_statewide_titles_see_all_members(self):
        for user in (self.president, self.secretary):
            self.client.force_login(user)
            response = self.client.get(reverse('staff:manage_staff'))
            self.assertEqual(response.status_code, 200)
            listed = {u.username for u in response.context['staff']}
            self.assertIn('s1a_dir_member_a', listed)
            self.assertIn('s1a_dir_member_b', listed)

    def test_lga_leader_sees_only_own_lga(self):
        self.client.force_login(self.lga_lead)
        response = self.client.get(reverse('staff:manage_staff'))
        self.assertEqual(response.status_code, 200)
        listed = {u.username for u in response.context['staff']}
        self.assertIn('s1a_dir_member_a', listed)
        self.assertNotIn('s1a_dir_member_b', listed)
        # A search naming the other area's member reveals nothing.
        response = self.client.get(reverse('staff:manage_staff'),
                                   {'search': 'Beta'})
        listed = {u.username for u in response.context['staff']}
        self.assertNotIn('s1a_dir_member_b', listed)
        # The jurisdiction list is scoped the same way.
        response = self.client.get(reverse('staff:my_jurisdiction_members'))
        self.assertEqual(response.status_code, 200)
        listed = {u.username for u in response.context['members']}
        self.assertIn('s1a_dir_member_a', listed)
        self.assertNotIn('s1a_dir_member_b', listed)

    def test_media_director_refused_full_directory(self):
        self.client.force_login(self.media)
        for name in ('staff:manage_staff', 'staff:my_jurisdiction_members'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)

    def test_export_is_president_only_and_logged(self):
        self.client.force_login(self.media)
        response = self.client.get(reverse('staff:export_members_csv'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MemberExportLog.objects.count(), 0)

        self.client.force_login(self.secretary)
        response = self.client.get(reverse('staff:export_members_csv'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MemberExportLog.objects.count(), 0)

        self.client.force_login(self.president)
        response = self.client.get(reverse('staff:export_members_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MemberExportLog.objects.count(), 1)
        log = MemberExportLog.objects.get()
        self.assertEqual(log.user_id, self.president.pk)
        self.assertEqual(log.format, 'csv')
        self.assertGreater(log.count, 0)

    def test_directory_paginates_at_25(self):
        for i in range(30):
            self.make_user(f's1a_page_{i:02d}', None, 'GENERAL')
        self.client.force_login(self.president)
        response = self.client.get(reverse('staff:manage_staff'))
        self.assertEqual(response.status_code, 200)
        page = response.context['page_obj']
        self.assertEqual(page.paginator.per_page, 25)
        self.assertEqual(len(response.context['staff']), 25)

    def test_mobilization_export_president_only_and_logged(self):
        engagement = self.make_user('s1a_dir_engagement',
                                    'Director of Community Engagement')
        self.client.force_login(engagement)
        response = self.client.get(reverse('staff:member_mobilization'),
                                   {'export': 'csv'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(MemberExportLog.objects.count(), 0)
        # The mobilisation page itself still works for its own role.
        response = self.client.get(reverse('staff:member_mobilization'))
        self.assertEqual(response.status_code, 200)

        self.client.force_login(self.president)
        response = self.client.get(reverse('staff:member_mobilization'),
                                   {'export': 'csv'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MemberExportLog.objects.count(), 1)
