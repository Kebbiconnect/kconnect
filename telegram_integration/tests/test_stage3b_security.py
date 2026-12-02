"""§32 Stage 3B tests — A-18 Telegram items.

Reproduced faults: the callback showed raw exception text to users;
a superuser-only developer bypass route created a verified Telegram
membership with no Telegram check (no test or setup step depended on
it — verified by searching the tree before removal).
"""
import time
from unittest.mock import patch

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from editorial.tests.helpers import make_user


class TelegramCallbackErrorTests(TestCase):
    def setUp(self):
        self.user = make_user('s3b_tg', title=None, role='GENERAL')
        self.client.force_login(self.user)

    def test_callback_hides_raw_error_text(self):
        with patch('telegram_integration.views.check_telegram_auth_hash',
                   return_value=True), patch(
                'telegram_integration.views.create_or_update_telegram_membership',
                side_effect=ValueError('RAW-PROVIDER-DETAIL-12345')):
            response = self.client.get(
                reverse('telegram_integration:callback'),
                {'id': '4242', 'hash': 'x',
                 'auth_date': str(int(time.time()))}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'RAW-PROVIDER-DETAIL-12345')
        self.assertContains(response, 'could not link your Telegram account')

    def test_callback_hides_unexpected_exception_text(self):
        with patch('telegram_integration.views.check_telegram_auth_hash',
                   return_value=True), patch(
                'telegram_integration.views.create_or_update_telegram_membership',
                side_effect=RuntimeError('RAW-CRASH-DETAIL-67890')):
            response = self.client.get(
                reverse('telegram_integration:callback'),
                {'id': '4242', 'hash': 'x',
                 'auth_date': str(int(time.time()))}, follow=True)
        self.assertNotContains(response, 'RAW-CRASH-DETAIL-67890')
        self.assertContains(response, 'An error occurred while linking Telegram')


class DeveloperBypassRemovedTests(TestCase):
    def test_bypass_route_is_gone(self):
        with self.assertRaises(NoReverseMatch):
            reverse('telegram_integration:dev_bypass')
        response = self.client.get('/join/telegram/bypass/')
        self.assertEqual(response.status_code, 404)
