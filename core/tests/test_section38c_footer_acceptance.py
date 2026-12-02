"""§38c (owner, 2 Dec 2026): footer layout/link swap and ONE combined
registration acceptance.

Footer: the Quick Links become a two-column list; the Code of Conduct
link sits with that main navigation; the Privacy Policy link moves to
the footer's bottom row (where Code of Conduct used to sit).

Registration: a single checkbox — "I accept the Code of Conduct and
the Privacy Policy", both documents linked from the line — and web
registration is blocked server-side without it. The acceptance record
(§35's PrivacyPolicyAcceptance) now stores BOTH versions in force.
App clients that predate the field do not send it; their acceptance
is recorded server-side, exactly as §35 arranged (see §39).
"""
import io

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from editorial.tests.helpers import geo
from leadership.models import RoleDefinition
from staff.models import PrivacyPolicyAcceptance, User


def _photo():
    out = io.BytesIO()
    Image.new('RGB', (16, 16), 'green').save(out, 'PNG')
    return SimpleUploadedFile('reg38c.png', out.getvalue(),
                              content_type='image/png')


class FooterLayoutTests(TestCase):
    def setUp(self):
        response = self.client.get(reverse('core:home'))
        self.assertEqual(response.status_code, 200)
        self.html = response.content.decode('utf-8')
        quick_start = self.html.index('Quick Links')
        connect_start = self.html.index('Connect', quick_start)
        self.quick_links = self.html[quick_start:connect_start]
        self.bottom_row = self.html[
            self.html.index('All rights reserved'):]

    def test_quick_links_are_two_columns(self):
        self.assertIn('grid-cols-2', self.quick_links)

    def test_code_of_conduct_sits_with_the_main_navigation(self):
        self.assertIn(reverse('core:code_of_conduct'), self.quick_links)
        self.assertIn('Code of Conduct', self.quick_links)

    def test_privacy_policy_left_the_quick_links(self):
        self.assertNotIn(reverse('core:privacy_policy'), self.quick_links)
        self.assertNotIn('Privacy Policy', self.quick_links)

    def test_privacy_policy_sits_in_the_bottom_row(self):
        self.assertIn(reverse('core:privacy_policy'), self.bottom_row)
        self.assertIn('Privacy Policy', self.bottom_row)
        self.assertNotIn('Code of Conduct', self.bottom_row)


class CombinedAcceptancePageTests(TestCase):
    def test_register_page_has_one_combined_acceptance(self):
        response = self.client.get(reverse('staff:register'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="agree_terms"')
        self.assertContains(response, 'I accept the')
        # Both documents are linked from the acceptance line itself.
        self.assertContains(response, reverse('core:code_of_conduct'))
        self.assertContains(response, reverse('core:privacy_policy'))


class CombinedAcceptanceWebTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone, self.lga, self.ward = geo()
        self.role_def, _ = RoleDefinition.objects.get_or_create(
            title='Section38C Test Seat', tier='STATE',
            defaults={'seat_number': 78})

    def payload(self, **overrides):
        data = {
            'username': 's38c_applicant',
            'email': 's38c@example.invalid',
            'first_name': 'Sani',
            'last_name': 'Garba',
            'phone': 's38c-phone',
            'gender': 'M',
            'password1': 'Str0ng-Local-Pass!',
            'password2': 'Str0ng-Local-Pass!',
            'zone': str(self.zone.pk),
            'lga': str(self.lga.pk),
            'role_definition': str(self.role_def.pk),
            'bio': 'Synthetic applicant.',
            'photo': _photo(),
        }
        data.update(overrides)
        return data

    def test_web_registration_blocked_without_the_checkbox(self):
        response = self.client.post(
            reverse('staff:register'), self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertIn('agree_terms', response.context['form_errors'])
        self.assertContains(
            response,
            'You must accept the Code of Conduct and the Privacy Policy')
        self.assertFalse(
            User.objects.filter(username='s38c_applicant').exists())
        self.assertFalse(PrivacyPolicyAcceptance.objects.exists())

    def test_web_registration_with_checkbox_records_both_versions(self):
        response = self.client.post(
            reverse('staff:register'), self.payload(agree_terms='on'))
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username='s38c_applicant')
        acceptance = PrivacyPolicyAcceptance.objects.get(user=user)
        self.assertEqual(acceptance.version, '2026-12-02')
        self.assertEqual(acceptance.code_of_conduct_version, '2026-12-02')
        self.assertIsNotNone(acceptance.accepted_at)


class CombinedAcceptanceApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone, self.lga, self.ward = geo()
        self.role_def, _ = RoleDefinition.objects.get_or_create(
            title='Section38C API Seat', tier='LGA',
            defaults={'seat_number': 3})

    def payload(self, **overrides):
        data = {
            'username': 's38c_api_user',
            'password': 'LocalOnly-Reg-38c!',
            'password_confirm': 'LocalOnly-Reg-38c!',
            'email': 's38capi@example.invalid',
            'first_name': 'Reg',
            'last_name': 'Combined',
            'phone': 'phone-s38c',
            'gender': 'F',
            'photo': _photo(),
            'zone': self.zone.pk,
            'lga': self.lga.pk,
            'role_definition': self.role_def.pk,
        }
        data.update(overrides)
        return data

    def test_api_registration_without_field_records_both_versions(self):
        # The current app build sends no acceptance field; acceptance
        # of both versions in force is recorded server-side (§39).
        response = APIClient().post(
            '/api/v1/auth/register/', self.payload(), format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(username='s38c_api_user')
        acceptance = PrivacyPolicyAcceptance.objects.get(user=user)
        self.assertEqual(acceptance.version, '2026-12-02')
        self.assertEqual(acceptance.code_of_conduct_version, '2026-12-02')

    def test_api_registration_with_checkbox_value_records_both(self):
        # A client that does send the combined acceptance (the web
        # form's value) registers the same way; blocking an unchecked
        # box is the web view's job, since DRF form parsing cannot
        # distinguish an absent checkbox from an explicit false.
        response = APIClient().post(
            '/api/v1/auth/register/', self.payload(agree_terms='true'),
            format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(username='s38c_api_user')
        acceptance = PrivacyPolicyAcceptance.objects.get(user=user)
        self.assertEqual(acceptance.code_of_conduct_version, '2026-12-02')
