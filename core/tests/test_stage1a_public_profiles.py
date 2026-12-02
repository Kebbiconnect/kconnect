"""§32 Stage 1A: A-01 public profiles (Decision 4) and A-02 support page."""
from django.test import TestCase
from django.urls import reverse

from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import User


class PublicProfileTests(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name='A01 Zone')
        self.lga = LGA.objects.create(name='A01 LGA', zone=self.zone)
        self.ward = Ward.objects.create(name='A01 Ward', lga=self.lga)
        self.role = RoleDefinition.objects.create(
            title='President', tier='STATE', seat_number=1)
        self.leader = User.objects.create_user(
            username='a01_leader', password='<redacted>',
            email='leader-personal@example.invalid', phone='08031112222',
            first_name='Office', last_name='Holder',
            bio='A short leader biography.',
            role='STATE', status='VERIFIED', role_definition=self.role,
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.member = User.objects.create_user(
            username='a01_member', password='<redacted>',
            email='member-personal@example.invalid', phone='08033334444',
            first_name='Ordinary', last_name='Member',
            role='GENERAL', status='VERIFIED',
            zone=self.zone, lga=self.lga, ward=self.ward)

    def test_leader_profile_hides_personal_contacts(self):
        response = self.client.get(
            reverse('core:view_profile', args=[self.leader.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('leader-personal@example.invalid', html)
        self.assertNotIn('08031112222', html)
        self.assertNotIn('mailto:leader-personal', html)
        self.assertNotIn('tel:08031112222', html)
        self.assertIn('Office Holder', html)
        self.assertIn('President', html)

    # §36 (owner, 2 Dec 2026) supersedes §34 (which itself superseded
    # the two §32 tests that were here). §34's visible "Call KPN"
    # button on KPN's official number is REMOVED: anonymous visitors
    # get NO contact action at all — no tel: link, no phone icon, no
    # number text. Member-only calling is covered separately below.
    def test_anonymous_profile_has_no_contact_action(self):
        response = self.client.get(
            reverse('core:view_profile', args=[self.leader.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('tel:', html)
        self.assertNotIn('Call KPN', html)
        self.assertNotIn('Call this leader', html)
        self.assertNotIn('08031112222', html)
        self.assertNotIn('mailto:', html)

    def test_stored_official_email_is_not_a_public_contact_action(self):
        # The official_email field and its data stay in place, but it
        # is not displayed or linked on the public page (§36: no
        # contact action of any kind for anonymous visitors).
        self.role.official_email = 'president-office@example.invalid'
        self.role.save()
        response = self.client.get(
            reverse('core:view_profile', args=[self.leader.pk]))
        self.assertNotContains(response, 'president-office@example.invalid')
        self.assertNotContains(response, 'leader-personal@example.invalid')
        self.assertNotContains(response, 'tel:')

    def test_ordinary_member_has_no_public_profile(self):
        response = self.client.get(
            reverse('core:view_profile', args=[self.member.pk]))
        self.assertEqual(response.status_code, 404)


class LeaderProfileMemberCallTests(TestCase):
    """§36 (owner, 2 Dec 2026): a signed-in VERIFIED KPN member viewing
    another leader's profile gets ONE phone-icon button whose tel:
    href carries that leader's own number from their member record.
    The number is never visible text; nobody else gets the icon."""

    def setUp(self):
        self.zone = Zone.objects.create(name='A01 Call Zone')
        self.lga = LGA.objects.create(name='A01 Call LGA', zone=self.zone)
        self.ward = Ward.objects.create(name='A01 Call Ward', lga=self.lga)
        self.role = RoleDefinition.objects.create(
            title='President', tier='STATE', seat_number=1)
        self.role2 = RoleDefinition.objects.create(
            title='Vice President', tier='STATE', seat_number=2)
        self.leader = User.objects.create_user(
            username='a01_call_leader', password='<redacted>',
            email='call-leader@example.invalid', phone='08031112222',
            first_name='Callable', last_name='Leader',
            role='STATE', status='VERIFIED', role_definition=self.role,
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.leader_no_phone = User.objects.create_user(
            username='a01_call_leader2', password='<redacted>',
            email='call-leader2@example.invalid', phone='',
            first_name='Phoneless', last_name='Leader',
            role='STATE', status='VERIFIED', role_definition=self.role2,
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.member = User.objects.create_user(
            username='a01_call_member', password='<redacted>',
            email='call-member@example.invalid', phone='08033334444',
            first_name='Verified', last_name='Viewer',
            role='GENERAL', status='VERIFIED',
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.pending = User.objects.create_user(
            username='a01_call_pending', password='<redacted>',
            email='call-pending@example.invalid', phone='08039998888',
            first_name='Pending', last_name='Viewer',
            role='GENERAL', status='PENDING',
            zone=self.zone, lga=self.lga, ward=self.ward)

    def test_member_gets_icon_dialling_the_leaders_own_number(self):
        self.client.force_login(self.member)
        response = self.client.get(
            reverse('core:view_profile', args=[self.leader.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        # Exactly one tel: link, carrying the LEADER's own number,
        # present only inside that href — never as visible text.
        self.assertEqual(html.count('tel:'), 1)
        self.assertIn('href="tel:08031112222"', html)
        self.assertEqual(html.count('08031112222'), 1)
        self.assertNotIn('>08031112222<', html)
        # Icon-only button with a number-free accessible label.
        self.assertIn('aria-label="Call this leader"', html)
        self.assertIn('fa-phone', html)
        self.assertNotIn('Call KPN', html)

    def test_member_viewing_own_profile_gets_no_icon(self):
        self.client.force_login(self.leader)
        response = self.client.get(
            reverse('core:view_profile', args=[self.leader.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('tel:', html)
        self.assertNotIn('Call this leader', html)

    def test_pending_account_gets_no_icon(self):
        self.client.force_login(self.pending)
        response = self.client.get(
            reverse('core:view_profile', args=[self.leader.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('tel:', html)
        self.assertNotIn('08031112222', html)

    def test_leader_without_phone_on_record_shows_no_icon(self):
        self.client.force_login(self.member)
        response = self.client.get(
            reverse('core:view_profile', args=[self.leader_no_phone.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('tel:', html)
        self.assertNotIn('Call this leader', html)


class LeadershipListContactTests(TestCase):
    """§36 (owner, 2 Dec 2026) supersedes §34: the Leadership directory
    carries NO contact action at all — not for anonymous visitors and
    not for signed-in members (calling happens only on the profile
    page). A-01 privacy stays in force: no personal phone or email."""

    def setUp(self):
        self.zone = Zone.objects.create(name='A01 List Zone')
        self.lga = LGA.objects.create(name='A01 List LGA', zone=self.zone)
        self.ward = Ward.objects.create(name='A01 List Ward', lga=self.lga)
        self.role = RoleDefinition.objects.create(
            title='President', tier='STATE', seat_number=1)
        self.leader = User.objects.create_user(
            username='a01_list_leader', password='<redacted>',
            email='list-personal@example.invalid', phone='08035556666',
            first_name='Listed', last_name='Leader',
            role='STATE', status='VERIFIED', role_definition=self.role,
            zone=self.zone, lga=self.lga, ward=self.ward)
        self.member = User.objects.create_user(
            username='a01_list_member', password='<redacted>',
            email='list-member@example.invalid', phone='08037778888',
            first_name='Listed', last_name='Viewer',
            role='GENERAL', status='VERIFIED',
            zone=self.zone, lga=self.lga, ward=self.ward)

    def test_anonymous_list_has_no_contact_action(self):
        response = self.client.get(reverse('core:leadership'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('tel:', html)
        self.assertNotIn('Call KPN', html)
        self.assertNotIn('kpn-person-call', html)

    def test_member_list_has_no_contact_action(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse('core:leadership'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('tel:', html)
        self.assertNotIn('Call KPN', html)
        self.assertNotIn('08035556666', html)

    def test_list_exposes_no_personal_contacts_or_mailto(self):
        response = self.client.get(reverse('core:leadership'))
        html = response.content.decode()
        self.assertNotIn('list-personal@example.invalid', html)
        self.assertNotIn('08035556666', html)
        self.assertNotIn('mailto:', html)
        self.assertNotIn('tel:08035556666', html)


class SupportPageTests(TestCase):
    def test_support_page_has_no_transfer_section_or_report_claim(self):
        response = self.client.get(reverse('core:support_us'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('copyAccountNumber', html)
        self.assertNotIn('navigator.clipboard', html)
        self.assertNotIn('Account Number', html)
        self.assertNotIn('Access Bank', html)
        self.assertNotIn('financial reports are published', html)
        self.assertIn('Transfer donations are not open yet', html)
        self.assertIn(reverse('core:contact'), html)
