"""§35 (owner, 2 Dec 2026): registration records acceptance of the
privacy policy version in force (A-03) — both the web form and the
app register through the one RegisterSerializer contract."""
import io

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from leadership.models import LGA, RoleDefinition, Ward, Zone
from staff.models import PrivacyPolicyAcceptance, User

API = '/api/v1/'


class PrivacyAcceptanceRecordingTests(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name='S35 Zone')
        self.lga = LGA.objects.create(name='S35 LGA', zone=self.zone)
        self.ward = Ward.objects.create(name='S35 Ward', lga=self.lga)
        self.rd, _ = RoleDefinition.objects.get_or_create(
            tier='LGA', title='LGA Administrative Officer',
            defaults={'seat_number': 2})

    def image(self):
        out = io.BytesIO()
        Image.new('RGB', (16, 16), 'green').save(out, 'PNG')
        return SimpleUploadedFile('reg35.png', out.getvalue(),
                                  content_type='image/png')

    def test_registration_records_policy_version_and_time(self):
        response = APIClient().post(API + 'auth/register/', {
            'username': 'reg35_user', 'password': 'LocalOnly-Reg-35!',
            'password_confirm': 'LocalOnly-Reg-35!',
            'email': 'reg35@example.invalid', 'first_name': 'Reg',
            'last_name': 'Privacy', 'phone': 'phone-reg35',
            'gender': 'F', 'photo': self.image(), 'zone': self.zone.pk,
            'lga': self.lga.pk, 'role_definition': self.rd.pk,
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(username='reg35_user')
        acceptance = PrivacyPolicyAcceptance.objects.get(user=user)
        self.assertEqual(acceptance.version, '2026-12-02')
        self.assertIsNotNone(acceptance.accepted_at)
        # §38c (2 Dec 2026): the one acceptance covers both documents,
        # so the code-of-conduct version in force is recorded too.
        self.assertEqual(acceptance.code_of_conduct_version, '2026-12-02')
