"""§32 dashboard cards (Stage 2): every stat card either shows a real
value from stored records within the viewer's authority, or is removed.

"Active" member definition used by the new cards: status VERIFIED and
is_active=True.
"""
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from donations.models import Donation, Expense
from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import User, WardMeeting
from telegram_integration.models import TelegramMembership

REMOVED_CARD_VARS = {
    'financial_secretary.html': ['members_paid', 'members_unpaid', 'total_collected'],
    'assistant_organizing_secretary.html': ['events_assisted', 'members_notified'],
    'welfare_officer.html': ['active_welfare_cases', 'resolved_welfare_cases'],
    'women_leader.html': ['welfare_cases'],
    'assistant_women_leader.html': ['welfare_cases'],
    'pr_officer.html': ['press_releases', 'media_mentions'],
    'lga_organizing_secretary.html': ['events_organized'],
    'lga_treasurer.html': ['financial_records'],
    'lga_supervisor.html': ['open_issues'],
    'lga_women_leader.html': ['welfare_cases'],
    'lga_welfare_officer.html': ['welfare_cases'],
    'lga_adviser.html': ['advisory_notes'],
    'ward_organizing_secretary.html': ['events_organized'],
    'ward_treasurer.html': ['financial_records'],
    'ward_supervisor.html': ['open_issues'],
    'ward_financial_secretary.html': ['payment_records'],
    'ward_adviser.html': ['advisory_notes'],
    'legal_ethics_adviser.html': ['guidelines_issued'],
}


def make_role(title, tier, seat):
    return RoleDefinition.objects.create(title=title, tier=tier, seat_number=seat)


class DashboardCardFixtures(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name='Cards Zone')
        self.lga_a = LGA.objects.create(name='Cards LGA A', zone=self.zone)
        self.lga_b = LGA.objects.create(name='Cards LGA B', zone=self.zone)
        self.ward_a = Ward.objects.create(name='Cards Ward A', lga=self.lga_a)
        self.ward_b = Ward.objects.create(name='Cards Ward B', lga=self.lga_b)
        self._telegram_seq = 880000000

    def make_user(self, username, title, tier, **kwargs):
        kwargs.setdefault('password', 'cards-pass')
        kwargs.setdefault('phone', username[:20])
        role = make_role(title, tier, abs(hash((title, tier))) % 900 + 1)
        user = User.objects.create_user(
            username=username, role=tier, status='VERIFIED',
            role_definition=role, **kwargs)
        self._telegram_seq += 1
        TelegramMembership.objects.create(
            user=user, telegram_user_id=self._telegram_seq,
            is_verified=True, telegram_status='member')
        return user


class FinanceDashboardCardTests(DashboardCardFixtures):
    def test_treasurer_income_expenses_and_recorded_balance(self):
        officer = self.make_user(
            'cards_finance', 'Director of Finance', 'STATE',
            zone=self.zone, lga=self.lga_a, ward=self.ward_a)
        Donation.objects.create(
            donor_name='Verified Donor', amount=Decimal('1000.00'),
            reference='CARD-REF-1', status='VERIFIED')
        Donation.objects.create(
            donor_name='Recorded Donor', amount=Decimal('500.00'),
            reference='CARD-REF-2', status='RECORDED')
        Donation.objects.create(
            donor_name='Unverified Donor', amount=Decimal('9999.00'),
            reference='CARD-REF-3', status='UNVERIFIED')
        Donation.objects.create(
            donor_name='Rejected Donor', amount=Decimal('777.00'),
            reference='CARD-REF-4', status='REJECTED')
        Expense.objects.create(
            description='Stored expense one', amount=Decimal('300.00'),
            category='OPERATIONS', date='2026-11-01')
        Expense.objects.create(
            description='Stored expense two', amount=Decimal('200.00'),
            category='EVENTS', date='2026-11-02')

        self.client.force_login(officer)
        response = self.client.get(reverse('staff:treasurer_dashboard'))
        self.assertEqual(response.status_code, 200)
        # Income = verified + recorded only; balance is the recorded
        # difference, labelled as such and not a bank balance.
        self.assertEqual(response.context['total_income'], Decimal('1500.00'))
        self.assertEqual(response.context['total_expenses'], Decimal('500.00'))
        self.assertEqual(response.context['balance'], Decimal('1000.00'))
        self.assertContains(response, 'Recorded Balance')
        self.assertContains(response, 'it is not a bank balance')

    def test_financial_secretary_dues_cards_removed(self):
        officer = self.make_user(
            'cards_finops', 'Finance Operations Officer', 'STATE',
            zone=self.zone, lga=self.lga_a, ward=self.ward_a)
        self.client.force_login(officer)
        response = self.client.get(reverse('staff:financial_secretary_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Members Paid')
        self.assertNotContains(response, 'Unpaid Members')
        self.assertNotContains(response, 'Total Collected')


class AreaDashboardCardTests(DashboardCardFixtures):
    def test_lga_supervisor_members_limited_to_own_lga(self):
        officer = self.make_user(
            'cards_lga_super', 'LGA Monitoring Officer', 'LGA',
            zone=self.zone, lga=self.lga_a, ward=self.ward_a)
        for name in ('cards_m1', 'cards_m2'):
            User.objects.create_user(
                username=name, password='x', phone=name,
                role='GENERAL', status='VERIFIED', lga=self.lga_a)
        User.objects.create_user(
            username='cards_m3', password='x', phone='cards_m3',
            role='GENERAL', status='VERIFIED', lga=self.lga_b)
        User.objects.create_user(
            username='cards_m4', password='x', phone='cards_m4',
            role='GENERAL', status='PENDING', lga=self.lga_a)

        self.client.force_login(officer)
        response = self.client.get(reverse('staff:lga_supervisor_dashboard'))
        self.assertEqual(response.status_code, 200)
        # Officer + 2 verified members in LGA A; LGA B and the pending
        # applicant are outside the count.
        self.assertEqual(response.context['members_in_lga'], 3)

    def test_lga_women_count_limited_to_own_lga(self):
        officer = self.make_user(
            'cards_lga_women', "LGA Women's Development Officer", 'LGA',
            zone=self.zone, lga=self.lga_a, ward=self.ward_a, gender='F')
        User.objects.create_user(
            username='cards_w1', password='x', phone='cards_w1',
            role='GENERAL', status='VERIFIED', gender='F', lga=self.lga_a)
        User.objects.create_user(
            username='cards_w2', password='x', phone='cards_w2',
            role='GENERAL', status='VERIFIED', gender='F', lga=self.lga_b)
        User.objects.create_user(
            username='cards_w3', password='x', phone='cards_w3',
            role='GENERAL', status='VERIFIED', gender='M', lga=self.lga_a)

        self.client.force_login(officer)
        response = self.client.get(reverse('staff:lga_women_leader_dashboard'))
        self.assertEqual(response.status_code, 200)
        # Officer + 1 verified active woman in LGA A.
        self.assertEqual(response.context['women_count'], 2)

    def test_ward_secretary_meetings_documented_limited_to_own_ward(self):
        officer = self.make_user(
            'cards_ward_sec', 'Ward Administrative Officer', 'WARD',
            zone=self.zone, lga=self.lga_a, ward=self.ward_a)
        WardMeeting.objects.create(
            ward=self.ward_a, meeting_type='GENERAL', title='Documented',
            date='2026-11-05', minutes='Minutes were recorded.')
        WardMeeting.objects.create(
            ward=self.ward_a, meeting_type='GENERAL', title='Undocumented',
            date='2026-11-06', minutes='')
        WardMeeting.objects.create(
            ward=self.ward_b, meeting_type='GENERAL', title='Other ward',
            date='2026-11-07', minutes='Minutes were recorded.')

        self.client.force_login(officer)
        response = self.client.get(reverse('staff:ward_secretary_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['meetings_documented'], 1)
        self.assertEqual(response.context['total_meetings'], 2)


class RemovedDashboardCardTemplateTests(TestCase):
    def test_removed_card_variables_no_longer_in_templates(self):
        base = Path(settings.BASE_DIR) / 'staff' / 'templates' / 'staff' / 'dashboards'
        for filename, variables in REMOVED_CARD_VARS.items():
            text = (base / filename).read_text()
            for variable in variables:
                with self.subTest(template=filename, variable=variable):
                    self.assertNotIn('{{' + variable, text)
                    self.assertNotIn('{{ ' + variable, text)
