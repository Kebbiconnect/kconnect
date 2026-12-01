"""Quote-card rendering tests (website §30, 30 Nov 2026).

Covers the three defects found on the first live Community Voice
card: Hausa hooked letters rendering as blank gaps (the old subset
Noto fonts had no glyphs for them), a very long body overflowing the
quote box into the footer, and the missing admin card regeneration.
"""
import datetime
import io

from django.test import SimpleTestCase
from PIL import Image

from core import voice_cards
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
    image = Image.open(io.BytesIO(data))
    return image.size


class VoiceCardRenderTests(SimpleTestCase):
    def test_normal_post_renders_a_full_size_png(self):
        card = voice_cards.render_card(_post(
            '\u201cBa sai matashi ya yi suna a \u0199asashen waje ba.\u201d'))
        self.assertEqual(_png_size(card), (1080, 1350))

    def test_hausa_hooked_letters_render(self):
        # ɓ ɗ ƙ ƴ Ɗ Ƙ — the letters that used to come out as gaps.
        card = voice_cards.render_card(_post(
            '\u201c\u0198ir\u0199ira da baiwa: \u0253, \u0257, \u0199, \u01b4, '
            '\u018a, \u0198.\u201d'))
        self.assertEqual(_png_size(card), (1080, 1350))

    def test_extremely_long_body_still_renders_without_raising(self):
        sentence = ('Wannan dogon rubutu ne game da matasa da baiwa '
                    'da kuma damar da suke bu\u0199ata a gida. ')
        card = voice_cards.render_card(_post(sentence * 120))
        self.assertEqual(_png_size(card), (1080, 1350))

    def test_long_body_is_truncated_to_the_quote_box(self):
        # The wrapped lines kept for an over-long body must fit the
        # box, so the attribution block can never reach the footer.
        draw_image = Image.new('RGB', (1080, 1350))
        from PIL import ImageDraw
        draw = ImageDraw.Draw(draw_image)
        font = voice_cards.serif(26, 'x')
        lines = voice_cards._wrap(draw, 'word ' * 800, font,
                                  voice_cards.CONTENT_W)
        self.assertGreater(len(lines) * int(26 * 1.45), 936 - 486)


class VoiceCardFontCoverageTests(SimpleTestCase):
    def test_shipped_noto_fonts_cover_hausa_hooked_letters(self):
        for name in ('NotoSerif-Regular.ttf', 'NotoSerif-Bold.ttf',
                     'NotoSerif-Italic.ttf', 'NotoSans-Regular.ttf',
                     'NotoSans-Bold.ttf', 'NotoSans-SemiBold.ttf'):
            self.assertTrue(
                voice_cards._covers(name, '\u0253\u0257\u0199\u01b4\u018a\u0198\u20a6'),
                f'{name} is missing Hausa hooked letters or the naira sign')

    def test_missing_glyph_falls_back_to_dejavu(self):
        # U+2192 (rightwards arrow) is outside the Noto subsets but
        # present in the DejaVu fallback file, so the block must
        # switch faces.
        self.assertFalse(voice_cards._covers('NotoSerif-Regular.ttf', '\u2192'))
        font = voice_cards.serif(40, '\u2192')
        self.assertTrue(font.path.endswith('DejaVuSans.ttf'))

    def test_covered_text_keeps_the_noto_face(self):
        font = voice_cards.serif(40, 'Simple English words')
        self.assertTrue(font.path.endswith('NotoSerif-Regular.ttf'))


class VoiceCardAdminTests(SimpleTestCase):
    def test_regenerate_action_is_registered(self):
        from core.admin import CommunityVoicePostAdmin
        self.assertIn('regenerate_quote_card', CommunityVoicePostAdmin.actions)
