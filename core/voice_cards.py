"""Quote-card rendering for editorial Community Voice posts.

Renders a 1080x1350 PNG card for a CommunityVoicePost, designed as a
finished editorial graphic: a deep-green ground with a ghosted serif
quotation mark, a gold-ringed KPN monogram and letterspaced header,
the resident's words set in a serif face in cream, a gold rule, the
attribution set as name / descriptor / platform line, and a footer
carrying the motto and the website address.

Fonts: subsetted Noto Serif / Noto Sans TrueType files ship in
``static/fonts/`` (Latin, Latin Extended and IPA Extensions coverage,
including the naira sign, curly quotes and the Hausa hooked letters
ɓ ɗ ƙ ƴ). As a second line of defence, every text block is checked
against its font's cmap before drawing: if a character is missing,
that block is drawn in the matching DejaVu face instead, so a letter
can never silently render as a blank gap.

``render_card(post)`` returns a ``django.core.files.base.ContentFile``
holding the PNG bytes, ready to save into ``post.card_image``.

§38 (2 Dec 2026): fontTools is an introspection helper only — it reads
font cmaps so a block can fall back to DejaVu when a glyph is missing.
It is declared in requirements.txt (fonttools==4.69.1), but the import
is defensive: between the §27 card renderer landing and §38, fontTools
was present in the development venv (installed for the §30 font
subsetting work) yet missing from requirements.txt, so on Render every
path that imported this module — voice publish, voice create and card
regeneration — died with ModuleNotFoundError while the whole local
suite passed. If the library is ever unavailable again, ``_covers``
trusts the bundled fonts (which ship with the code and are verified
for the scripts KPN publishes in) instead of failing the publish.
"""
import io
import os

from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image, ImageDraw, ImageFont

try:
    from fontTools.ttLib import TTFont
except ImportError:  # §38: never let a missing helper 500 a publish.
    TTFont = None

WIDTH, HEIGHT = 1080, 1350
MARGIN = 92
CONTENT_W = WIDTH - 2 * MARGIN

TOP_GREEN = (12, 58, 35)        # #0c3a23
BOTTOM_GREEN = (7, 38, 22)      # #072616
GHOST_GREEN = (17, 68, 39)      # ghost quotation mark
GOLD = (217, 154, 22)           # #d99a16
GOLD_MUTED = (146, 110, 44)     # hairlines on green
GOLD_SOFT = (216, 197, 143)     # descriptor line
CREAM = (246, 241, 227)         # quote + name
SAGE = (178, 196, 182)          # header small line
SAGE_MUTED = (157, 180, 164)    # meta line
DIVIDER = (30, 81, 54)          # footer hairline

_FONT_DIR = os.path.join(settings.BASE_DIR, 'static', 'fonts')


_CMAP_CACHE = {}

# Sentinel for "coverage could not be checked" (fontTools unavailable),
# distinct from None ("the font file itself could not be read").
_UNVERIFIED = object()


def _cmap(filename):
    """Best cmap for a font file in ``_FONT_DIR`` (cached); None if the
    file cannot be read; ``_UNVERIFIED`` if fontTools is unavailable."""
    if TTFont is None:
        return _UNVERIFIED
    if filename not in _CMAP_CACHE:
        try:
            _CMAP_CACHE[filename] = TTFont(
                os.path.join(_FONT_DIR, filename), lazy=True).getBestCmap()
        except Exception:
            _CMAP_CACHE[filename] = None
    return _CMAP_CACHE[filename]


def _covers(filename, text):
    """True when the font's cmap has a glyph for every char of ``text``.

    When coverage cannot be checked at all (fontTools unavailable,
    §38), trust the bundled face: the fonts ship with this code and are
    verified for Latin, Latin Extended, IPA Extensions, the naira sign
    and the Hausa hooked letters. An unreadable font file still falls
    back, exactly as before."""
    cmap = _cmap(filename)
    if cmap is _UNVERIFIED:
        return True
    if cmap is None:
        return False
    return all(ord(ch) in cmap for ch in text)


def _font(name, fallback, size, text=''):
    """Load ``name`` at ``size``; if it cannot draw ``text`` (a glyph is
    missing), load the DejaVu ``fallback`` face instead."""
    chosen = name if _covers(name, text) else fallback
    path = os.path.join(_FONT_DIR, chosen)
    if not os.path.exists(path):
        path = os.path.join(_FONT_DIR, fallback)
    return ImageFont.truetype(path, size)


def serif(size, text=''):
    return _font('NotoSerif-Regular.ttf', 'DejaVuSans.ttf', size, text)


def serif_bold(size, text=''):
    return _font('NotoSerif-Bold.ttf', 'DejaVuSans-Bold.ttf', size, text)


def serif_italic(size, text=''):
    return _font('NotoSerif-Italic.ttf', 'DejaVuSans-Oblique.ttf', size, text)


def sans(size, text=''):
    return _font('NotoSans-Regular.ttf', 'DejaVuSans.ttf', size, text)


def sans_semibold(size, text=''):
    return _font('NotoSans-SemiBold.ttf', 'DejaVuSans-Bold.ttf', size, text)


def sans_bold(size, text=''):
    return _font('NotoSans-Bold.ttf', 'DejaVuSans-Bold.ttf', size, text)


def _tracked_width(draw, text, font, tracking):
    if not text:
        return 0
    return sum(draw.textlength(ch, font=font) for ch in text) + tracking * (len(text) - 1)


def _draw_tracked(draw, x, y, text, font, fill, tracking):
    cx = x
    for ch in text:
        draw.text((cx, y), ch, font=font, fill=fill)
        cx += draw.textlength(ch, font=font) + tracking
    return cx


def _wrap(draw, text, font, max_width):
    lines = []
    for paragraph in (text or '').split('\n'):
        words = paragraph.split()
        if not words:
            lines.append('')
            continue
        line = words[0]
        for word in words[1:]:
            trial = line + ' ' + word
            if draw.textlength(trial, font=font) <= max_width:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def _split_attribution(attribution):
    text = (attribution or '').strip()
    for sep in (' — ', ' – ', ' - '):
        if sep in text:
            name, descriptor = text.split(sep, 1)
            return name.strip(), descriptor.strip()
    return text, ''


def render_card(post):
    """Render the quote card for ``post``; returns a ContentFile (PNG)."""
    image = Image.new('RGB', (WIDTH, HEIGHT), BOTTOM_GREEN)
    draw = ImageDraw.Draw(image)

    # Ground: a quiet vertical gradient, lighter at the top.
    for y in range(HEIGHT):
        t = y / HEIGHT
        row = tuple(int(TOP_GREEN[i] + (BOTTOM_GREEN[i] - TOP_GREEN[i]) * t)
                    for i in range(3))
        draw.line([(0, y), (WIDTH, y)], fill=row)

    # Ghost quotation mark, oversized, drifting off the top-right.
    draw.text((612, 96), '\u201c', font=serif_bold(660, '\u201c'), fill=GHOST_GREEN)

    # Header: gold-ringed monogram + wordmark lines.
    disc_cx, disc_cy, disc_r = MARGIN + 42, 128, 42
    draw.ellipse([disc_cx - disc_r, disc_cy - disc_r,
                  disc_cx + disc_r, disc_cy + disc_r],
                 outline=GOLD, width=4)
    mono = 'KPN'
    mono_font = sans_bold(29, mono)
    mw = draw.textlength(mono, font=mono_font)
    draw.text((disc_cx - mw / 2, disc_cy - 19), mono, font=mono_font, fill=GOLD)
    head_x = MARGIN + 108
    _draw_tracked(draw, head_x, 92, 'KEBBI PROGRESSIVE YOUTH NETWORK',
                  sans_semibold(24, 'KEBBI PROGRESSIVE YOUTH NETWORK'), SAGE, 4)
    _draw_tracked(draw, head_x, 130, 'COMMUNITY VOICE',
                  sans_bold(41, 'COMMUNITY VOICE'), GOLD, 7)
    draw.rectangle([MARGIN, 216, WIDTH - MARGIN, 218], fill=GOLD_MUTED)

    # Quotation mark above the words.
    draw.text((MARGIN - 6, 252), '\u201c', font=serif_bold(180, '\u201c'), fill=GOLD)

    # The quote: serif, cream, sized down until it sits comfortably.
    # However long the body is, the wrapped lines are capped at the
    # quote box (with an ellipsis on the last kept line) so the
    # attribution block below can never be pushed into the footer.
    body_text = (post.body or '').strip()
    quote_top = 486
    quote_bottom_limit = 936
    box_height = quote_bottom_limit - quote_top
    size = 68
    font = serif(size, body_text)
    lines = _wrap(draw, body_text, font, CONTENT_W)
    line_height = int(size * 1.45)
    while len(lines) * line_height > box_height and size > 26:
        size -= 2
        font = serif(size, body_text)
        lines = _wrap(draw, body_text, font, CONTENT_W)
        line_height = int(size * 1.45)
    if len(lines) * line_height > box_height:
        max_lines = max(1, box_height // line_height)
        lines = lines[:max_lines]
        last = lines[-1].rstrip()
        while last and draw.textlength(last + '\u2026', font=font) > CONTENT_W:
            cut = last.rfind(' ')
            last = last[:cut] if cut > 0 else last[:-1]
        lines[-1] = (last + '\u2026') if last else '\u2026'
    y = quote_top
    for line in lines:
        draw.text((MARGIN, y), line, font=font, fill=CREAM)
        y += line_height
    quote_end = y

    # Gold rule, then the attribution block.
    rule_y = quote_end + 44
    draw.rectangle([MARGIN, rule_y, MARGIN + 72, rule_y + 5], fill=GOLD)
    name, descriptor = _split_attribution(post.attribution)
    name_y = rule_y + 36
    if name:
        draw.text((MARGIN, name_y), name[:60],
                  font=sans_bold(40, name[:60]), fill=CREAM)
    block_y = name_y + 62
    if descriptor:
        draw.text((MARGIN, block_y), descriptor[:70],
                  font=serif_italic(33, descriptor[:70]), fill=GOLD_SOFT)
        block_y += 52
    meta_bits = []
    if post.platform:
        meta_bits.append(post.get_platform_display())
    if post.post_date:
        meta_bits.append(post.post_date.strftime('%d %B %Y'))
    if getattr(post, 'format_label', ''):
        meta_bits.append(post.format_label)
    if meta_bits:
        meta_text = ' · '.join(meta_bits).upper()
        _draw_tracked(draw, MARGIN, block_y, meta_text,
                      sans(25, meta_text), SAGE_MUTED, 2)

    # Footer: hairline, motto left, address right, gold baseline.
    draw.rectangle([MARGIN, 1206, WIDTH - MARGIN, 1207], fill=DIVIDER)
    draw.text((MARGIN, 1236), 'One Voice, One Change',
              font=serif_italic(33, 'One Voice, One Change'), fill=GOLD)
    addr = 'kpn.com.ng'
    addr_font = sans_semibold(26, addr)
    aw = draw.textlength(addr, font=addr_font)
    draw.text((WIDTH - MARGIN - aw, 1242), addr, font=addr_font, fill=SAGE)
    draw.rectangle([0, HEIGHT - 8, WIDTH, HEIGHT], fill=GOLD)

    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return ContentFile(buffer.getvalue())
