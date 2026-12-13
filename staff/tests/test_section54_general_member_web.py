"""Section 54 (12 Dec 2026): General Member registration is app-only.

Owner ruling (27 Nov 2026): the website registration page is for
leadership applications only; General Member registration exists only
in the KPN app. The old page merely CSS-hid a General Member radio
(``flex ... hidden``), so any CSS failure/order change revealed it,
and the shared serializer's no-position error invited applicants to
"apply as a General Member" on the web. Both are removed; these tests
pin the restriction.
"""
import io

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from editorial.tests.helpers import geo
from leadership.models import RoleDefinition
from staff.models import User


def _photo():
    out = io.BytesIO()
    Image.new('RGB', (16, 16), 'green').save(out, 'PNG')
    return SimpleUploadedFile('reg54.png', out.getvalue(),
                              content_type='image/png')


class GeneralMemberWebRestrictionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone, self.lga, self.ward = geo()
        self.role_def, _ = RoleDefinition.objects.get_or_create(
            title='Section54 Test Seat', tier='STATE',
            defaults={'seat_number': 78})

    def payload(self, **overrides):
        data = {
            'username': 's54_applicant',
            'email': 's54@example.invalid',
            'first_name': 'Amina',
            'last_name': 'Bello',
            'phone': 's54-phone',
            'gender': 'F',
            'password1': 'Str0ng-Local-Pass!',
            'password2': 'Str0ng-Local-Pass!',
            'zone': str(self.zone.pk),
            'lga': str(self.lga.pk),
            'ward': str(self.ward.pk),
            'bio': 'Synthetic applicant.',
            'photo': _photo(),
            'agree_terms': 'on',
        }
        data.update(overrides)
        return data

    def test_register_page_has_no_general_member_option(self):
        response = self.client.get(reverse('staff:register'))
        self.assertEqual(response.status_code, 200)
        # No hidden remnants: no radio, no role-type choice at all.
        self.assertNotContains(response, 'id="general_member"')
        self.assertNotContains(response, 'GENERAL_MEMBER')
        self.assertNotContains(response, 'name="role_type"')
        self.assertNotContains(response, 'Join as a member of KPN')
        # §62 owner correction: no note, no call-to-action card.
        self.assertNotContains(response, 'Please note')
        self.assertNotContains(response, 'leadership applications only')
        self.assertNotContains(response, 'Joining as a General Member?')

    def test_web_post_without_position_rejected(self):
        response = self.client.post(
            reverse('staff:register'), self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertIn('role_definition', response.context['form_errors'])
        self.assertContains(response, 'Choose a leadership position.')
        self.assertNotContains(response, 'apply as a General Member')
        self.assertFalse(
            User.objects.filter(username='s54_applicant').exists())

    def test_web_post_general_member_flag_creates_nothing(self):
        # A crafted web POST carrying the app-only flag (and the old
        # role_type value) must not create a General Member: the web
        # view whitelists its payload and never forwards the flag.
        response = self.client.post(
            reverse('staff:register'),
            self.payload(general_member='true',
                         role_type='GENERAL_MEMBER'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            User.objects.filter(username='s54_applicant').exists())
        self.assertFalse(
            User.objects.filter(role='GENERAL',
                                email='s54@example.invalid').exists())

    def test_web_leadership_registration_still_works(self):
        response = self.client.post(
            reverse('staff:register'),
            self.payload(role_definition=str(self.role_def.pk)))
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username='s54_applicant')
        self.assertEqual(user.role_definition, self.role_def)
        self.assertNotEqual(user.role, 'GENERAL')

    def test_vacant_roles_api_offers_leadership_tiers_only(self):
        response = self.client.get(
            reverse('staff:check_vacant_roles'),
            {'zone_id': self.zone.pk, 'lga_id': self.lga.pk,
             'ward_id': self.ward.pk})
        self.assertEqual(response.status_code, 200)
        tiers = {role['tier'] for role in response.json()['vacant_roles']}
        self.assertNotIn('GENERAL', tiers)
        self.assertTrue(tiers <= {'STATE', 'ZONAL', 'LGA', 'WARD'})

    def test_download_page_directs_general_members_to_app(self):
        response = self.client.get(reverse('core:download_app'))
        self.assertContains(
            response, 'General members join KPN')
        self.assertContains(
            response, 'leadership applications are made on the website')
