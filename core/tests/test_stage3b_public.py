"""§32 Stage 3B tests — A-08 (contact form + report evidence),
A-15 (methodology / corrections / conduct) and A-18 (CSP header,
POST-only mark-notifications-read).

Reproduced faults: the contact view read raw POST values and put the
typed name in the email subject, with no form validation, rate limit
or spam control; community-report evidence video had no server-side
type/size check; tracker pages linked "Methodology" to the general
About page and no methodology/corrections pages existed; the Code of
Conduct FAQ repeated whole sections verbatim; no CSP header was sent;
mark-notifications-read changed state on GET.
"""
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.forms import PublicCommunityReportForm
from core.models import Notification
from editorial.tests.helpers import geo, make_user


class ContactFormTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_invalid_contact_submission_rejected_with_field_errors(self):
        response = self.client.post(reverse('core:contact'), {
            'name': 'Test Sender', 'email': 'not-an-email',
            'message': 'Hello'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('email', response.context['form'].errors)
        self.assertEqual(len(mail.outbox), 0)

    def test_contact_subject_contains_no_user_input(self):
        with patch('core.views.send_mail', return_value=1) as send:
            response = self.client.post(reverse('core:contact'), {
                'name': 'Mallory Header Injector',
                'email': 'mallory@example.invalid',
                'message': 'Synthetic message'})
        self.assertEqual(response.status_code, 302)
        subject = send.call_args.kwargs['subject']
        self.assertEqual(subject, 'Website contact message')
        self.assertNotIn('Mallory', subject)
        self.assertIn('Mallory Header Injector',
                      send.call_args.kwargs['message'])

    def test_contact_honeypot_rejects_spam(self):
        response = self.client.post(reverse('core:contact'), {
            'name': 'Bot', 'email': 'bot@example.invalid',
            'message': 'spam', 'website': 'http://spam.example'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('website', response.context['form'].errors)
        self.assertEqual(len(mail.outbox), 0)

    def test_contact_rate_limit_trips(self):
        # The project's existing pattern: django-ratelimit 5/hour per IP.
        with patch('core.views.send_mail', return_value=1):
            for i in range(5):
                response = self.client.post(reverse('core:contact'), {
                    'name': 'Sender', 'email': 's@example.invalid',
                    'message': f'message {i}'})
                self.assertEqual(response.status_code, 302)
            response = self.client.post(reverse('core:contact'), {
                'name': 'Sender', 'email': 's@example.invalid',
                'message': 'one too many'})
        self.assertEqual(response.status_code, 403)


class EvidenceVideoTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone, self.lga, self.ward = geo()

    def _data(self, video):
        return {
            'reporter_name': 'Public Reporter', 'category': 'HEALTH',
            'lga': str(self.lga.pk), 'location_details': 'By the clinic',
            'what_happened': 'A concern was raised.',
        }, {'evidence_video': video}

    def test_wrong_type_video_rejected(self):
        data, files = self._data(SimpleUploadedFile(
            'notes.txt', b'not a video', content_type='text/plain'))
        form = PublicCommunityReportForm(data, files)
        self.assertFalse(form.is_valid())
        self.assertIn('evidence_video', form.errors)

    def test_wrong_extension_video_rejected(self):
        data, files = self._data(SimpleUploadedFile(
            'clip.avi', b'1234', content_type='video/avi'))
        form = PublicCommunityReportForm(data, files)
        self.assertFalse(form.is_valid())
        self.assertIn('evidence_video', form.errors)

    def test_oversized_video_rejected(self):
        big = SimpleUploadedFile(
            'clip.mp4', b'x' * (20 * 1024 * 1024 + 1),
            content_type='video/mp4')
        data, files = self._data(big)
        form = PublicCommunityReportForm(data, files)
        self.assertFalse(form.is_valid())
        self.assertIn('evidence_video', form.errors)
        self.assertIn('20 MB', str(form.errors['evidence_video']))

    def test_valid_video_accepted(self):
        data, files = self._data(SimpleUploadedFile(
            'clip.mp4', b'1234', content_type='video/mp4'))
        form = PublicCommunityReportForm(data, files)
        self.assertTrue(form.is_valid(), form.errors)


class MethodologyCorrectionsTests(TestCase):
    def test_methodology_page_defines_statuses(self):
        response = self.client.get(reverse('core:methodology'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Completed — verified')
        self.assertContains(response, 'Reported abandoned')
        self.assertContains(response, 'Verified abandoned')
        self.assertContains(response, 'Emerging — early signs')
        self.assertContains(response, 'Director of Media')

    def test_corrections_page_describes_record_based_corrections(self):
        response = self.client.get(reverse('core:corrections'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Correction')
        self.assertContains(response, 'Clarification')
        self.assertContains(response, 'Redaction')
        self.assertContains(response, reverse('core:contact'))

    def test_tracker_pages_link_methodology_not_about(self):
        response = self.client.get(reverse('promises:list'))
        self.assertContains(response, reverse('core:methodology'))
        response = self.client.get(reverse('projects:list'))
        self.assertContains(response, reverse('core:methodology'))
        response = self.client.get(reverse('signals:list'))
        self.assertContains(response, reverse('core:methodology'))

    def test_footer_links_methodology_and_corrections(self):
        response = self.client.get(reverse('core:home'))
        self.assertContains(response, reverse('core:methodology'))
        self.assertContains(response, reverse('core:corrections'))


class CodeOfConductStage3BTests(TestCase):
    def setUp(self):
        self.response = self.client.get(reverse('core:code_of_conduct'))
        self.content = self.response.content.decode()

    def test_confidential_route_named_without_address(self):
        self.assertContains(
            self.response, 'Director of Legal Affairs &amp; Ethics')
        self.assertContains(
            self.response,
            'The confidential online route is not yet available.')

    def test_safeguarding_strengthened_from_constitution(self):
        self.assertContains(
            self.response, 'harassment, intimidation and political violence')
        self.assertContains(
            self.response, 'sensitive information shall be handled with care')

    def test_faq_no_longer_repeats_sanctions_list(self):
        # The sanctions list now appears once (in Disciplinary
        # measures), not again verbatim in the FAQ.
        self.assertEqual(
            self.content.count('A formal written warning'), 1)
        self.assertEqual(
            self.content.count('Mandatory repayment of misappropriated funds'), 1)


class SecurityHeaderAndNotificationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_csp_report_only_header_present_and_pages_render(self):
        response = self.client.get(reverse('core:home'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('Content-Security-Policy-Report-Only', response.headers)
        header = response.headers['Content-Security-Policy-Report-Only']
        self.assertIn("default-src 'self'", header)
        # Report-only: no enforcing CSP header is sent.
        self.assertNotIn('Content-Security-Policy', response.headers)

    def test_mark_notifications_read_is_post_only(self):
        user = make_user('s3b_notif', title=None, role='GENERAL')
        note = Notification.objects.create(
            user=user, title='Synthetic', message='Synthetic body')
        self.client.force_login(user)
        response = self.client.get(reverse('core:mark_notifications_read'))
        self.assertEqual(response.status_code, 405)
        note.refresh_from_db()
        self.assertFalse(note.is_read)
        response = self.client.post(reverse('core:mark_notifications_read'))
        self.assertEqual(response.status_code, 302)
        note.refresh_from_db()
        self.assertTrue(note.is_read)
