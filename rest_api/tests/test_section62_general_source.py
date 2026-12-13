"""Section 62 (13 Dec 2026): General Member registration is app-only and
client-checked. The public register endpoint previously honoured the
general_member flag from any caller; browsers and unidentified direct
callers are now refused, the current app (OkHttp UA) and newer builds
(X-KPN-Client header) still register, leadership applications are
unaffected, and the registration source is recorded."""
from rest_framework.test import APIClient

from staff.models import User
from rest_api.tests.test_section26 import Section26Base


class GeneralRegistrationClientGateTests(Section26Base):
    def post(self, headers, **extra):
        data = {
            'username': 's62_applicant', 'password': 'S62-Local-Password-1!',
            'password_confirm': 'S62-Local-Password-1!',
            'email': 's62@example.invalid', 'first_name': 'Amina',
            'last_name': 'Bello', 'phone': 's62-applicant-phone',
            'gender': 'F', 'photo': self.image(),
            'zone': self.z.pk, 'lga': self.l.pk, 'ward': self.w.pk,
            'general_member': 'true',
        }
        data.update(extra)
        with self.captureOnCommitCallbacks(execute=True):
            return APIClient().post('/api/v1/auth/register/', data,
                                    format='multipart', **headers)

    def test_browser_general_registration_refused(self):
        r = self.post({'HTTP_USER_AGENT': 'Mozilla/5.0 (Linux; Android 14) Chrome/120'})
        self.assertEqual(r.status_code, 400, r.content[:400])
        self.assertFalse(User.objects.filter(username='s62_applicant').exists())

    def test_unidentified_direct_caller_refused(self):
        r = self.post({})
        self.assertEqual(r.status_code, 400, r.content[:400])
        self.assertFalse(User.objects.filter(username='s62_applicant').exists())

    def test_current_app_okhttp_user_agent_accepted_and_recorded(self):
        r = self.post({'HTTP_USER_AGENT': 'okhttp/4.12.0'})
        self.assertEqual(r.status_code, 201, r.content[:400])
        user = User.objects.get(username='s62_applicant')
        self.assertEqual(user.role, 'GENERAL')
        self.assertEqual(user.registration_source, 'app')

    def test_new_app_client_header_accepted(self):
        r = self.post({'HTTP_X_KPN_CLIENT': 'android-app'})
        self.assertEqual(r.status_code, 201, r.content[:400])
        self.assertEqual(User.objects.get(username='s62_applicant')
                         .registration_source, 'app')

    def test_leadership_application_from_browser_unaffected(self):
        from leadership.models import RoleDefinition
        rd = RoleDefinition.objects.create(tier='WARD', title='Ward Leader',
                                           seat_number=1)
        r = self.post({'HTTP_USER_AGENT': 'Mozilla/5.0 Chrome/120'},
                      general_member='false', role_definition=rd.pk)
        self.assertEqual(r.status_code, 201, r.content[:400])
        user = User.objects.get(username='s62_applicant')
        self.assertEqual(user.role, 'WARD')
        self.assertEqual(user.registration_source, 'browser')
