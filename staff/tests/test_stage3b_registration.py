"""§32 Stage 3B tests — A-07 registration and A-18 logout.

Reproduced faults: a failed registration redirected and cleared the
form; passwords needed only 6 characters and common passwords were
accepted (settings had only MinimumLengthValidator(6)); the Ward
label claimed the field was required when the service treats it as
optional (except Ward-tier seats); a password-reset delivery failure
produced a different response for existing accounts, revealing them;
logout changed state on GET.
"""
import io
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile

from editorial.tests.helpers import geo
from leadership.models import RoleDefinition
from staff.models import User


def _photo():
    out = io.BytesIO()
    Image.new('RGB', (16, 16), 'green').save(out, 'PNG')
    return SimpleUploadedFile('reg.png', out.getvalue(),
                              content_type='image/png')


class RegistrationRedisplayTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone, self.lga, self.ward = geo()
        self.role_def, _ = RoleDefinition.objects.get_or_create(
            title='Stage3B Test Seat', tier='STATE',
            defaults={'seat_number': 77})

    def payload(self, **overrides):
        data = {
            'username': 'stage3b_applicant',
            'email': 'applicant@example.invalid',
            'first_name': 'Amina',
            'last_name': 'Bello',
            'phone': 'stage3b-phone',
            'gender': 'F',
            'password1': 'Str0ng-Local-Pass!',
            'password2': 'Str0ng-Local-Pass!',
            'zone': str(self.zone.pk),
            'lga': str(self.lga.pk),
            'role_definition': str(self.role_def.pk),
            'bio': 'Synthetic applicant.',
            'photo': _photo(),
            # §38c (2 Dec 2026): the form's single combined acceptance
            # (Code of Conduct + Privacy Policy) is enforced by the
            # server; a browser that checked the box sends this.
            'agree_terms': 'on',
        }
        data.update(overrides)
        return data

    def test_failed_registration_keeps_safe_entries_and_field_errors(self):
        User.objects.create_user(
            username='stage3b_existing', email='taken@example.invalid',
            phone='stage3b-other')
        response = self.client.post(
            reverse('staff:register'),
            self.payload(email='taken@example.invalid'))
        # Same form redisplayed (200), not a redirect that clears it.
        self.assertEqual(response.status_code, 200)
        # Safe entries kept.
        self.assertContains(response, 'value="Amina"')
        self.assertContains(response, 'value="taken@example.invalid"')
        self.assertContains(response, 'Synthetic applicant.')
        # The duplicate-email error sits on the email field, friendly.
        self.assertContains(response, 'already registered')
        self.assertEqual(response.context['form_errors']['email'],
                         ['This value is already registered.'])
        # Passwords are never put back into the page.
        self.assertNotContains(response, 'Str0ng-Local-Pass!')
        self.assertFalse(
            User.objects.filter(username='stage3b_applicant').exists())

    def test_short_password_rejected_on_web(self):
        response = self.client.post(
            reverse('staff:register'),
            self.payload(password1='Ab1!xyz', password2='Ab1!xyz'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('password1', response.context['form_errors'])
        self.assertContains(response, 'at least 8 characters')
        self.assertFalse(
            User.objects.filter(username='stage3b_applicant').exists())

    def test_common_password_rejected_on_web(self):
        response = self.client.post(
            reverse('staff:register'),
            self.payload(password1='password', password2='password'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('password1', response.context['form_errors'])
        self.assertContains(response, 'too common')
        self.assertFalse(
            User.objects.filter(username='stage3b_applicant').exists())

    def test_ward_labelled_optional(self):
        response = self.client.get(reverse('staff:register'))
        self.assertContains(response, 'Ward (Optional)')
        self.assertNotContains(response, 'Ward *')

    def test_valid_registration_still_works(self):
        response = self.client.post(
            reverse('staff:register'), self.payload())
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            User.objects.filter(username='stage3b_applicant').exists())


class PasswordResetPrivacyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username='stage3b_reset', email='reset@example.invalid',
            phone='stage3b-reset', status='VERIFIED')

    GENERIC = ('If an account with that email exists, password reset '
               'instructions have been sent.')

    def _post_reset(self, email):
        # follow=True renders (and so consumes) the flash messages on
        # the login page, exactly as a browser would see them.
        return self.client.post(
            reverse('staff:forgot_password'), {'email': email},
            follow=True)

    def test_reset_response_identical_for_existing_and_unknown(self):
        with patch('staff.emails.send_password_reset_email',
                   return_value=1):
            existing = self._post_reset('reset@example.invalid')
        unknown = self._post_reset('nobody@example.invalid')
        self.assertEqual(existing.status_code, unknown.status_code)
        self.assertEqual(existing.redirect_chain, unknown.redirect_chain)
        for response in (existing, unknown):
            self.assertContains(response, self.GENERIC)
            self.assertNotContains(response, 'could not deliver')

    def test_reset_delivery_failure_still_identical(self):
        # Before the fix, a delivery failure for an existing account
        # returned a different message and redirect — revealing the
        # account exists.
        with patch('staff.emails.send_password_reset_email',
                   return_value=0):
            failed_delivery = self._post_reset('reset@example.invalid')
        unknown = self._post_reset('nobody@example.invalid')
        self.assertEqual(
            failed_delivery.redirect_chain, unknown.redirect_chain)
        self.assertContains(failed_delivery, self.GENERIC)
        self.assertNotContains(failed_delivery, 'could not deliver')


class LogoutPostOnlyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username='stage3b_logout', phone='stage3b-logout',
            status='VERIFIED')
        self.client.force_login(self.user)

    def test_get_logout_does_not_log_out(self):
        response = self.client.get(reverse('staff:logout'))
        self.assertEqual(response.status_code, 405)
        # Still signed in: the profile page does not bounce to login.
        profile = self.client.get(reverse('staff:profile'))
        self.assertNotEqual(profile.status_code, 302)

    def test_post_logout_logs_out(self):
        response = self.client.post(reverse('staff:logout'))
        self.assertEqual(response.status_code, 302)
        profile = self.client.get(reverse('staff:profile'))
        self.assertEqual(profile.status_code, 302)
        self.assertIn('login', profile.url)
