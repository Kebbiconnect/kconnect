"""§32 W-05 / W-06 / W-08 tests: one permission source, repaired staff
routes, programme area limits, Telegram legacy titles, role table."""
from pathlib import Path

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from donations.models import Donation
from leadership.capabilities import capabilities_for
from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import User, WomensProgram, WelfareProgram
from staff.quick_actions import actions_for
from telegram_integration.permissions import requires_telegram


def make_user(username, title, tier, zone=None, lga=None, ward=None, seat=1):
    rd, _ = RoleDefinition.objects.get_or_create(
        title=title, tier=tier, defaults={'seat_number': seat})
    return User.objects.create_user(
        username=username, phone=username, role=tier, status='VERIFIED',
        role_definition=rd, zone=zone, lga=lga, ward=ward)


class StageW05W06W08Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.zone = Zone.objects.create(name='W0506 zone')
        cls.lga1 = LGA.objects.create(name='W0506 LGA One', zone=cls.zone)
        cls.lga2 = LGA.objects.create(name='W0506 LGA Two', zone=cls.zone)
        cls.ward1 = Ward.objects.create(name='W0506 Ward One', lga=cls.lga1)
        cls.ward2 = Ward.objects.create(name='W0506 Ward Two', lga=cls.lga2)
        cls.president = make_user('w_president', 'President', 'STATE', cls.zone, cls.lga1, cls.ward1)
        cls.media = make_user('w_media', 'Director of Media & Communications', 'STATE', cls.zone, cls.lga1, cls.ward1)
        cls.gensec = make_user('w_gensec', 'General Secretary', 'STATE', cls.zone, cls.lga1, cls.ward1)
        cls.finance_dir = make_user('w_findir', 'Director of Finance', 'STATE', cls.zone, cls.lga1, cls.ward1)
        cls.finance_ops = make_user('w_finops', 'Finance Operations Officer', 'STATE', cls.zone, cls.lga1, cls.ward1)
        cls.lga_lead1 = make_user('w_lga_lead1', 'LGA Network Lead', 'LGA', cls.zone, cls.lga1, cls.ward1)
        cls.ward_lead1 = make_user('w_ward_lead1', 'Ward Community Lead', 'WARD', cls.zone, cls.lga1, cls.ward1)
        cls.lga_women = make_user('w_lga_women', "LGA Women's Development Officer", 'LGA', cls.zone, cls.lga1, cls.ward1)
        cls.lga_support = make_user('w_lga_support', 'LGA Member Support Officer', 'LGA', cls.zone, cls.lga1, cls.ward1)
        cls.ward_support = make_user('w_ward_support', 'Ward Community Support Officer', 'WARD', cls.zone, cls.lga1, cls.ward1)
        cls.senatorial = make_user('w_senatorial', 'Senatorial Director', 'ZONAL', cls.zone, cls.lga1, cls.ward1)
        cls.member1 = User.objects.create_user(username='w_member1', phone='wm1', role='GENERAL', status='VERIFIED', zone=cls.zone, lga=cls.lga1, ward=cls.ward1)
        cls.member2 = User.objects.create_user(username='w_member2', phone='wm2', role='GENERAL', status='VERIFIED', zone=cls.zone, lga=cls.lga2, ward=cls.ward2)
        cls.prog_own = WomensProgram.objects.create(title='Own LGA women programme', description='x', program_type='OTHER', lga=cls.lga1, zone=cls.zone)
        cls.prog_other = WomensProgram.objects.create(title='Other LGA women programme', description='x', program_type='OTHER', lga=cls.lga2, zone=cls.zone)
        cls.welfare_own = WelfareProgram.objects.create(title='Own LGA welfare programme', description='x', program_type='OTHER', lga=cls.lga1, zone=cls.zone)
        cls.welfare_other = WelfareProgram.objects.create(title='Other LGA welfare programme', description='x', program_type='OTHER', lga=cls.lga2, zone=cls.zone)

    # --- W-06.1 donations: Enter -> Verify -> Record with the two roles
    def test_donation_enter_verify_record_full_path(self):
        keys = {a['key'] for a in actions_for(self.finance_ops)}
        self.assertIn('donations_to_record', keys)
        queue = next(a for a in actions_for(self.finance_ops) if a['key'] == 'donations_to_record')
        self.assertEqual(queue['url'], reverse('donations:financial_secretary_donations'))
        # Enter (Director of Finance)
        self.client.force_login(self.finance_dir)
        r = self.client.post(reverse('donations:add_donation'),
                             {'donor_name': 'A Donor', 'amount': '5000', 'reference': 'REF-W06-1', 'notes': ''})
        self.assertEqual(r.status_code, 302)
        donation = Donation.objects.get(reference='REF-W06-1')
        self.assertEqual(donation.status, 'UNVERIFIED')
        # Finance Operations cannot verify; President cannot verify either.
        self.client.force_login(self.finance_ops)
        self.assertNotEqual(self.client.post(reverse('donations:verify_donation', args=[donation.pk])).status_code, 200)
        donation.refresh_from_db(); self.assertEqual(donation.status, 'UNVERIFIED')
        # Verify (Director of Finance)
        self.client.force_login(self.finance_dir)
        self.client.post(reverse('donations:verify_donation', args=[donation.pk]))
        donation.refresh_from_db(); self.assertEqual(donation.status, 'VERIFIED')
        # The queue shows it to Finance Operations, who records it.
        self.client.force_login(self.finance_ops)
        page = self.client.get(reverse('donations:financial_secretary_donations'))
        self.assertEqual(page.status_code, 200)
        self.assertIn(donation, list(page.context['verified_donations']))
        self.client.post(reverse('donations:record_donation', args=[donation.pk]))
        donation.refresh_from_db()
        self.assertEqual(donation.status, 'RECORDED')
        self.assertEqual(donation.recorded_by, self.finance_ops)
        self.assertEqual(donation.verified_by, self.finance_dir)

    # --- W-06.2 area-limited team lists
    def test_lga_and_ward_leads_see_only_own_area_members(self):
        for user, own, other in ((self.lga_lead1, self.member1, self.member2),
                                 (self.ward_lead1, self.member1, self.member2)):
            self.client.force_login(user)
            r = self.client.get(reverse('staff:my_jurisdiction_members'))
            self.assertEqual(r.status_code, 200)
            pks = {u.pk for u in r.context['page_obj'].object_list}
            self.assertIn(own.pk, pks)
            self.assertNotIn(other.pk, pks)
        # The dashboard templates no longer link to the state-only page.
        for name in ('lga_coordinator.html', 'ward_coordinator.html'):
            text = (Path(__file__).resolve().parents[1] / 'templates' / 'staff' / 'dashboards' / name).read_text()
            self.assertNotIn("staff:manage_staff", text)
            self.assertIn("staff:my_jurisdiction_members", text)

    # --- W-06.3 article review for President, Media Director, General Secretary
    def test_article_review_shortcut_and_queue_for_all_three_roles(self):
        self.assertIn('REVIEW_ARTICLES', capabilities_for(self.gensec))
        for user in (self.president, self.media, self.gensec):
            self.assertIn('editorial', {a['key'] for a in actions_for(user)})
            self.client.force_login(user)
            r = self.client.get(reverse('campaigns:approval_queue'))
            self.assertEqual(r.status_code, 200, user.username)

    # --- W-06.4 exactly one Announcements shortcut, create on that page
    def test_single_announcements_shortcut_with_create_on_page(self):
        actions = actions_for(self.president)
        ann = [a for a in actions if 'announcement' in a['key'] or 'Announcement' in a['label']]
        self.assertEqual(len(ann), 1)
        self.assertEqual(ann[0]['url'], reverse('staff:announcements_list'))
        self.assertIn('CREATE_ANNOUNCEMENT', capabilities_for(self.president))
        self.client.force_login(self.president)
        page = self.client.get(reverse('staff:announcements_list'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, reverse('staff:create_announcement'))

    # --- W-05 programme powers: LGA area-limited (web + API), Ward removed
    def test_lga_women_officer_sees_only_own_lga_programmes_web_and_api(self):
        self.client.force_login(self.lga_women)
        r = self.client.get(reverse('staff:womens_programs_list'))
        self.assertEqual(r.status_code, 200)
        titles = {p.title for p in r.context['programs']}
        self.assertIn('Own LGA women programme', titles)
        self.assertNotIn('Other LGA women programme', titles)
        # Editing another LGA's programme is a 404, not a form.
        r = self.client.get(reverse('staff:edit_womens_program', args=[self.prog_other.pk]))
        self.assertEqual(r.status_code, 404)
        # API scope agrees.
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(AccessToken.for_user(self.lga_women)))
        data = client.get('/api/v1/programs/women/')
        self.assertEqual(data.status_code, 200)
        api_titles = {row['title'] for row in data.data['results']}
        self.assertIn('Own LGA women programme', api_titles)
        self.assertNotIn('Other LGA women programme', api_titles)

    def test_lga_support_officer_welfare_area_limited_and_ward_officer_has_no_programme_power(self):
        self.assertIn('MANAGE_PROGRAMS_WELFARE', capabilities_for(self.lga_support))
        self.assertNotIn('MANAGE_PROGRAMS_WELFARE', capabilities_for(self.ward_support))
        self.assertNotIn('MANAGE_PROGRAM_PARTICIPANTS', capabilities_for(self.ward_support))
        self.client.force_login(self.lga_support)
        r = self.client.get(reverse('staff:welfare_programs_list'))
        self.assertEqual(r.status_code, 200)
        titles = {p.title for p in r.context['programs']}
        self.assertIn('Own LGA welfare programme', titles)
        self.assertNotIn('Other LGA welfare programme', titles)
        # President / Media Director no longer pass programme management
        # through the old super-access decorator.
        for user in (self.president, self.media):
            self.client.force_login(user)
            r = self.client.get(reverse('staff:womens_programs_list'))
            self.assertNotEqual(r.status_code, 200, user.username)

    # --- W-05 no shortcut leads to a refusal (sample of roles)
    def test_no_shortcut_leads_to_refusal_for_sample_roles(self):
        sample = [self.president, self.media, self.gensec, self.finance_dir,
                  self.finance_ops, self.lga_women, self.lga_support, self.lga_lead1]
        for user in sample:
            self.client.force_login(user)
            for action in actions_for(user):
                with self.subTest(user=user.username, action=action['key']):
                    page = self.client.get(action['url'])
                    self.assertEqual(page.status_code, 200, (user.username, action['key'], getattr(page, 'url', None)))

    # --- W-05 role table documentation matches the code
    def test_role_permissions_doc_matches_capabilities(self):
        doc = (Path(__file__).resolve().parents[2] / 'docs' / 'ROLE-PERMISSIONS.md').read_text()
        rows = {}
        for line in doc.splitlines():
            if line.startswith('| ') and line.count('|') >= 4 and 'Role title' not in line and '---' not in line:
                cells = [c.strip() for c in line.strip().strip('|').split('|')]
                if len(cells) == 3:
                    rows[cells[0]] = cells[2]
        for user, title in ((self.president, 'President'), (self.gensec, 'General Secretary'),
                            (self.media, 'Director of Media & Communications'),
                            (self.lga_women, "LGA Women's Development Officer"),
                            (self.ward_support, 'Ward Community Support Officer'),
                            (self.finance_ops, 'Finance Operations Officer')):
            self.assertIn(title, rows)
            expected = ', '.join(capabilities_for(user)) or '—'
            self.assertEqual(rows[title], expected, title)

    # --- W-08 Telegram requirement works with stored legacy titles
    def test_telegram_requirement_canonicalises_legacy_titles(self):
        cases = [('State Coordinator', True), ('Treasurer', True),
                 ('Financial Secretary', True), ('LGA Coordinator', True),
                 ('Ward Coordinator', True), ('Zonal Coordinator', True),
                 ('LGA Secretary', False), ('Ward Secretary', False)]
        for i, (legacy, expected) in enumerate(cases):
            tier = 'STATE' if legacy in ('State Coordinator', 'Treasurer', 'Financial Secretary') else ('ZONAL' if legacy == 'Zonal Coordinator' else ('LGA' if legacy.startswith('LGA') else 'WARD'))
            user = make_user(f'w_legacy_{i}', legacy, tier, self.zone, self.lga1, self.ward1, seat=90 + i)
            self.assertEqual(requires_telegram(user), expected, legacy)
