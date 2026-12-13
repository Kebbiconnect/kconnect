"""§56 — Google Analytics 4 install (owner, 13 Dec 2026).

GA4 measurement ID G-86RXFZM8DD in the shared base template only,
privacy-respecting config (advertising/Google Signals off, no
user-ID, sanitised page paths), honest disclosure on /privacy/.
"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

BASE = Path(settings.BASE_DIR)
MEASUREMENT_ID = "G-86RXFZM8DD"


def read(*parts):
    return BASE.joinpath(*parts).read_text(encoding="utf-8")


class AnalyticsTagTests(SimpleTestCase):
    def test_single_tag_in_base_template(self):
        base = read("templates", "base.html")
        self.assertEqual(base.count(MEASUREMENT_ID), 1)
        self.assertIn("https://www.googletagmanager.com/gtag/js?id=", base)
        self.assertIn("s.async = true", base)

    def test_privacy_respecting_config(self):
        base = read("templates", "base.html")
        self.assertIn("anonymize_ip: true", base)
        self.assertIn("allow_google_signals: false", base)
        self.assertIn("allow_ad_personalization_signals: false", base)
        self.assertNotIn("user_id", base.split("MEASUREMENT_ID")[1].split("</script>")[0])
        # Page paths sanitised: query dropped, numeric IDs replaced.
        self.assertIn("page_path: safePath", base)
        self.assertIn("page_location: window.location.origin + safePath", base)
        # Consent gating hook for a future banner.
        self.assertIn("kpnSetAnalyticsConsent", base)
        self.assertIn("ga-disable-", base)

    def test_staff_shell_not_measured(self):
        # staff_shell is the rejected D-05 sample shell; dashboards
        # extend base.html and are measured through it.
        shell = read("templates", "staff", "staff_shell.html")
        self.assertNotIn(MEASUREMENT_ID, shell)
        self.assertNotIn("googletagmanager", shell)

    def test_no_other_template_carries_tag(self):
        hits = []
        for path in BASE.joinpath("templates").rglob("*.html"):
            if MEASUREMENT_ID in path.read_text(encoding="utf-8", errors="ignore"):
                hits.append(str(path.relative_to(BASE)))
        for app_templates in BASE.glob("*/templates/**/*.html"):
            if MEASUREMENT_ID in app_templates.read_text(encoding="utf-8", errors="ignore"):
                hits.append(str(app_templates.relative_to(BASE)))
        self.assertEqual(sorted(set(hits)), ["templates/base.html"])


class AnalyticsDisclosureTests(TestCase):
    def test_privacy_page_discloses_analytics(self):
        response = self.client.get(reverse("core:privacy_policy"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("Website measurement (Google Analytics)", body)
        self.assertIn("Google Analytics 4", body)
        self.assertIn("outside Nigeria", body)
        self.assertIn("gaoptout", body)
        self.assertIn("Last updated: 13 December 2026", body)
        # Tag present exactly once on the rendered page.
        self.assertEqual(body.count(MEASUREMENT_ID), 1)

    def test_home_page_has_single_tag(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().count(MEASUREMENT_ID), 1)
