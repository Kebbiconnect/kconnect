"""§61 horizontal-overflow fix pins (owner video, 13 Dec 2026).

Browser-measured root cause: long URLs / unbroken words in the article
body and end cards had no overflow-wrap, stretching a 390px phone page
to 2,184px. These tests pin the CSS contract; the rendered proof is the
100-check browser sweep recorded in the §61 report.
"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class Section61OverflowCssTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.css = (Path(settings.BASE_DIR) / 'static' / 'staff' / 'css'
                   / 'kpn-design.css').read_text()
        cls.section = cls.css.split('§61 — Horizontal overflow fix', 1)[1]

    def test_backstop_clip_not_hidden_so_sticky_header_survives(self):
        self.assertIn('html,body{max-width:100%;overflow-x:clip}', self.section)

    def test_long_words_and_urls_wrap_in_article_surfaces(self):
        for selector in ('.kpn-article-body', '.kpn-article-end-card',
                         '.kpn-article-facts', '.kpn-article-breadcrumb'):
            self.assertIn(selector, self.section)
        self.assertIn('overflow-wrap:anywhere', self.section)

    def test_media_and_tables_cannot_widen_page(self):
        self.assertIn('img,video,iframe,embed,object,canvas{max-width:100%}',
                      self.section)
        self.assertIn('.kpn-table-scroll,.table-responsive{max-width:100%;overflow-x:auto',
                      self.section)
        self.assertIn('minmax(min(190px,100%),1fr)', self.section)

    def test_cache_bust_bumped(self):
        base = (Path(settings.BASE_DIR) / 'templates' / 'base.html').read_text()
        self.assertIn('liquid-glass-61', base)
