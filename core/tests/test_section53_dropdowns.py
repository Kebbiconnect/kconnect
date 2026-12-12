"""§53 — dropdown consistency + notification panel fix.

Owner (live site, 12 Dec 2026): the notification dropdown opened
clipped at the top (header/Mark-all-read and bell hidden), and
appearance/registration/other selects still opened as old native
sheets. The fix is a shared liquid-glass dropdown component in
liquid-glass.js that progressively enhances every <select>
(native control stays underneath) plus notification-panel
positioning that outranks .lg-glass-panel{position:relative}.
"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

BASE = Path(settings.BASE_DIR)


def read(*parts):
    return BASE.joinpath(*parts).read_text(encoding="utf-8")


class GlassDropdownAssetTests(SimpleTestCase):
    def test_component_enhances_every_select(self):
        js = read("static", "staff", "js", "liquid-glass.js")
        self.assertIn("bindGlassSelects", js)
        self.assertIn('document.querySelectorAll("select")', js)
        # Native control remains the form control underneath.
        self.assertIn("lg-select-native", js)
        self.assertIn('dispatchEvent(new Event("change"', js)
        # Dependent options (ward follows LGA) stay in sync.
        self.assertIn("MutationObserver", js)
        # Keyboard + ARIA listbox semantics.
        self.assertIn('"listbox"', js)
        self.assertIn("aria-activedescendant", js)
        self.assertIn('"ArrowDown"', js)
        self.assertIn('"Escape"', js)

    def test_glass_dropdown_styles(self):
        css = read("static", "staff", "css", "kpn-design.css")
        self.assertIn(".lg-select-trigger", css)
        self.assertIn(".lg-select-panel", css)
        self.assertIn(".lg-select-option.is-selected", css)
        self.assertIn("min-height:44px", css)  # tap targets
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("forced-colors", css)

    def test_notification_panel_positioning_outranks_glass_panel(self):
        css = read("static", "staff", "css", "kpn-design.css")
        # Root cause: .lg-glass-panel{position:relative} overrode
        # the menu positioning. §53 rules must come later and win.
        self.assertGreater(
            css.rindex(".kpn-nav .kpn-notification-menu"),
            css.index(".lg-glass-panel{"),
        )
        self.assertIn("top:72px", css)  # mobile: below the 64px bar
        self.assertIn(".kpn-notification-scroll", css)

    def test_cache_bust_bumped_in_both_shells(self):
        for parts in (("templates", "base.html"),
                      ("templates", "staff", "staff_shell.html")):
            html = read(*parts)
            self.assertIn("kpn-design.css' %}?v=liquid-glass-53", html)
            self.assertIn("liquid-glass.js' %}?v=liquid-glass-53", html)


class GlassDropdownPageTests(TestCase):
    def test_register_page_ships_selects_and_component(self):
        response = self.client.get(reverse("staff:register"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for field_id in ("gender", "zone", "lga", "ward",
                         "leadership_tier", "role_definition"):
            self.assertIn(f'id="{field_id}"', html)
        self.assertIn("liquid-glass.js", html)
        self.assertIn("data-appearance-select", html)

    def test_home_ships_appearance_select_and_component(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("data-appearance-select", html)
        self.assertIn("liquid-glass.js", html)
