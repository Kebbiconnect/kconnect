"""A-12: the base-layout logo must stay small (it renders at 32-40px)."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class LogoWeightTests(SimpleTestCase):
    def test_logo_under_40kb(self):
        logo = Path(settings.BASE_DIR) / 'static' / 'images' / 'kpn-logo.png'
        self.assertTrue(logo.exists())
        # Optimised 256px version is 16,827 bytes; 40 KB ceiling gives slack.
        self.assertLess(logo.stat().st_size, 40 * 1024)

    def test_mobile_hero_variants_exist_and_are_smaller(self):
        img = Path(settings.BASE_DIR) / 'static' / 'img'
        for name in ('home', 'community', 'leadership', 'projects',
                     'newsroom'):
            desktop = img / f'{name}-hero.jpg'
            mobile = img / f'{name}-hero-mobile.jpg'
            self.assertTrue(mobile.exists(), name)
            self.assertLess(mobile.stat().st_size,
                            desktop.stat().st_size, name)
