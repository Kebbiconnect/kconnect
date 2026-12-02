"""§32 Stage 3B tests — A-07: the app/API registration path enforces
the same password policy as the web (both call validate_password()
against the shared AUTH_PASSWORD_VALIDATORS in KPN/settings.py:
MinimumLengthValidator(8) + CommonPasswordValidator), and A-08: the
API contact subject never contains the typed name.
"""
import io
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from PIL import Image
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile

from editorial.tests.helpers import geo
from leadership.models import RoleDefinition
from staff.models import User


def _photo():
    out = io.BytesIO()
    Image.new('RGB', (16, 16), 'green').save(out, 'PNG')
    return SimpleUploadedFile('reg.png', out.getvalue(),
                              content_type='image/png')


class ApiRegistrationPasswordPolicyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.zone, self.lga, self.ward = geo()
        self.role_def, _ = RoleDefinition.objects.get_or_create(
            title='Stage3B API Seat', tier='STATE',
            defaults={'seat_number': 78})

    def payload(self, password):
        return {
            'username': 'stage3b_api_applicant',
            'password': password, 'password_confirm': password,
            'email': 'api-applicant@example.invalid',
            'first_name': 'Api', 'last_name': 'Applicant',
            'phone': 'stage3b-api-phone', 'gender': 'M',
            'photo': _photo(), 'zone': self.zone.pk, 'lga': self.lga.pk,
            'role_definition': self.role_def.pk,
        }

    def test_short_password_rejected_on_api(self):
        response = self.client.post(
            '/api/v1/auth/register/', self.payload('Ab1!xyz'),
            format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('at least 8 characters', str(response.data))
        self.assertFalse(
            User.objects.filter(username='stage3b_api_applicant').exists())

    def test_common_password_rejected_on_api(self):
        response = self.client.post(
            '/api/v1/auth/register/', self.payload('password'),
            format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('too common', str(response.data))
        self.assertFalse(
            User.objects.filter(username='stage3b_api_applicant').exists())


class ApiContactSubjectTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    @patch('rest_api.workflow_views.send_mail', return_value=1)
    def test_api_contact_subject_contains_no_user_input(self, send):
        response = self.client.post(
            '/api/v1/content/contact/',
            {'name': 'Mallory Header Injector',
             'email': 'mallory@example.invalid',
             'message': 'Synthetic message'}, format='json')
        self.assertEqual(response.status_code, 201)
        subject = send.call_args.args[0]
        self.assertEqual(subject, 'Website contact message')
        self.assertNotIn('Mallory', subject)
        self.assertIn('Mallory Header Injector', send.call_args.args[1])
