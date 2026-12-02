"""§38 (2 Dec 2026): regression tests for the live Community Voice 500s.

Root cause: ``core.voice_cards`` imported ``fontTools`` at module top,
but fonttools was never declared in requirements.txt — it existed only
in the development venv (installed for the §30 font-subsetting work).
Render installs requirements.txt only, so in production every path
that renders a quote card (voice publish via the desk or the brain,
voice create, card regeneration) died with ModuleNotFoundError while
the whole local suite passed.

These tests pin both halves of the fix: the dependency is declared,
and the renderer degrades gracefully if the library is ever missing
again (publishing must never 500 over a glyph-coverage helper).
"""
import datetime
import importlib
import io
import os
import sys

from django.conf import settings
from django.test import SimpleTestCase
from PIL import Image

from core.models import CommunityVoicePost


def _post(body, attribution='Bello Muhammad (@bellobk001)'):
    return CommunityVoicePost(
        title='Test voice',
        body=body,
        attribution=attribution,
        platform='THREADS',
        source_url='https://www.threads.com/@bellobk001/post/example',
        post_date=datetime.date(2026, 11, 29),
        category='COMMUNITY',
        status='PUBLISHED',
    )


def _png_size(content_file):
    data = content_file.read()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    return Image.open(io.BytesIO(data)).size


class RequirementsDeclarationTests(SimpleTestCase):
    def test_fonttools_is_declared_in_requirements(self):
        path = os.path.join(settings.BASE_DIR, 'requirements.txt')
        with open(path, encoding='utf-8') as handle:
            lines = [line.strip().lower() for line in handle if line.strip()]
        self.assertTrue(
            any(line.startswith('fonttools') for line in lines),
            'fonttools must be declared in requirements.txt: '
            'core.voice_cards imports fontTools and production '
            'installs requirements.txt only (§38).')


class RenderWithoutFontToolsTests(SimpleTestCase):
    """Simulate the production defect: fontTools absent at import time.

    The module is re-imported fresh with fontTools poisoned in
    sys.modules, exactly as a Render worker without the package would
    experience it. The original modules are restored afterwards.
    """

    def _import_voice_cards_without_fonttools(self):
        saved = {}
        for name in ('fontTools', 'fontTools.ttLib', 'core.voice_cards'):
            saved[name] = sys.modules.get(name)
        sys.modules['fontTools'] = None
        sys.modules['fontTools.ttLib'] = None
        sys.modules.pop('core.voice_cards', None)
        try:
            module = importlib.import_module('core.voice_cards')
        finally:
            pass
        return module, saved

    def _restore(self, saved):
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def test_module_imports_and_renders_without_fonttools(self):
        module, saved = self._import_voice_cards_without_fonttools()
        try:
            self.assertIsNone(module.TTFont)
            card = module.render_card(_post(
                '“We are ready to work. What we need is a chance.”'))
            self.assertEqual(_png_size(card), (1080, 1350))
        finally:
            self._restore(saved)

    def test_unverifiable_coverage_trusts_the_bundled_face(self):
        module, saved = self._import_voice_cards_without_fonttools()
        try:
            # No cmap to check against: the bundled Noto face is
            # trusted rather than falling back or failing (§38).
            self.assertTrue(
                module._covers('NotoSerif-Regular.ttf', 'Simple words'))
            font = module.serif(40, 'Simple English words')
            self.assertTrue(font.path.endswith('NotoSerif-Regular.ttf'))
        finally:
            self._restore(saved)

    def test_long_body_renders_without_fonttools(self):
        # The voice-post-1 overflow case, under the missing-library
        # condition that took the live publish path down.
        module, saved = self._import_voice_cards_without_fonttools()
        try:
            sentence = ('Wannan dogon rubutu ne game da matasa da baiwa '
                        'da kuma damar da suke bukata a gida. ')
            card = module.render_card(_post(sentence * 120))
            self.assertEqual(_png_size(card), (1080, 1350))
        finally:
            self._restore(saved)
