"""PWA install prompt behaviour tests (§29, owner instruction 2026-11-30).

The owner complained the install banner popped up on every page visit.
§29 makes the prompt rare and platform-aware, all inside the install
prompt script in templates/base.html:

- prompt state persists in localStorage under ``kpn_install_prompt_v2``;
- the banner shows at most once per 30 days, and is suppressed for
  90 days after a dismissal or an action; an installed app never sees it;
- Android users are offered the native APK (a Download button that
  checks /download-app/apk/ first), never the PWA install;
- iOS Safari users get manual Share -> Add to Home Screen guidance;
- desktop keeps the beforeinstallprompt Install flow, cooldown-gated.

The JavaScript itself runs in browsers, so these tests pin the rendered
markup of a page that extends base.html (the home page) to the required
logic markers, so a future edit cannot silently drop them.
"""

from django.test import TestCase
from django.urls import reverse


class PwaPromptTemplateTests(TestCase):
    """The rendered home page carries the §29 prompt logic."""

    @classmethod
    def setUpTestData(cls):
        cls.url = reverse('core:home')

    def get_html(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode('utf-8')

    def test_prompt_state_storage_key_present(self):
        html = self.get_html()
        self.assertIn('kpn_install_prompt_v2', html)
        self.assertIn('localStorage', html)

    def test_cooldown_constants_present(self):
        html = self.get_html()
        # Show at most once per 30 days; 90 days after dismiss/action.
        self.assertIn('30 * 24 * 60 * 60 * 1000', html)
        self.assertIn('90 * 24 * 60 * 60 * 1000', html)
        self.assertIn('shown_at', html)
        self.assertIn('dismissed_at', html)
        self.assertIn('action_at', html)

    def test_installed_and_standalone_guards_present(self):
        html = self.get_html()
        self.assertIn('appinstalled', html)
        self.assertIn('installed: true', html)
        self.assertIn('(display-mode: standalone)', html)

    def test_android_branch_offers_native_apk(self):
        html = self.get_html()
        self.assertIn('Get the KPN App', html)
        self.assertIn('Download the official Android app.', html)
        self.assertIn('data-kpn-prompt="download"', html)
        # The APK availability check runs before navigating anywhere.
        self.assertIn("fetch('/download-app/apk/', { method: 'HEAD' })", html)
        self.assertIn("'/download-app/'", html)

    def test_ios_guidance_branch_present(self):
        html = self.get_html()
        self.assertIn(
            'Install KPN: tap the Share button, then Add to Home Screen.',
            html,
        )
        self.assertIn('Got it', html)
        # In-app iOS browsers are excluded from the guidance branch.
        self.assertIn('CriOS', html)
        self.assertIn('FxiOS', html)

    def test_desktop_install_flow_kept(self):
        html = self.get_html()
        self.assertIn('beforeinstallprompt', html)
        self.assertIn('deferredPrompt.prompt()', html)
        self.assertIn('Install KPN to Home Screen', html)

    def test_service_worker_registration_unchanged(self):
        html = self.get_html()
        self.assertIn('serviceWorker', html)
        self.assertIn("navigator.serviceWorker.register(", html)
