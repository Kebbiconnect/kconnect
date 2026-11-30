"""Quote-card rendering for editorial Community Voice posts.

Renders a 1080x1350 PNG card for a CommunityVoicePost, designed as a
finished editorial graphic: a deep-green ground with a ghosted serif
quotation mark, a gold-ringed KPN monogram and letterspaced header,
the resident's words set in a serif face in cream, a gold rule, the
attribution set as name / descriptor / platform line, and a footer
carrying the motto and the website address.

Fonts: subsetted Noto Serif / Noto Sans TrueType files ship in
``static/fonts/`` (Latin coverage incl. the naira sign and curly
quotes); DejaVu files in the same folder are the fallback.

``render_card(post)`` returns a ``django.core.files.base.ContentFile``
holding the PNG bytes, ready to save into ``post.card_image``.
"""
import io
import os

from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image, ImageDraw, ImageFont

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


def _font(name, fallback, size):
    path = os.path.join(_FONT_DIR, name)
    if not os.path.exists(path):
        path = os.path.join(_FONT_DIR, fallback)
    return ImageFont.truetype(path, size)


def serif(size):
    return _font('NotoSerif-Regular.ttf', 'DejaVuSans.ttf', size)


def serif_bold(size):
    return _font('NotoSerif-Bold.ttf', 'DejaVuSans-Bold.ttf', size)


def serif_italic(size):
    return _font('NotoSerif-Italic.ttf', 'DejaVuSans-Oblique.ttf', size)


def sans(size):
    return _font('NotoSans-Regular.ttf', 'DejaVuSans.ttf', size)


def sans_semibold(size):
    return _font('NotoSans-SemiBold.ttf', 'DejaVuSans-Bold.ttf', size)


def sans_bold(size):
    return _font('NotoSans-Bold.ttf', 'DejaVuSans-Bold.ttf', size)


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
    draw.text((612, 96), '\u201c', font=serif_bold(660), fill=GHOST_GREEN)

    # Header: gold-ringed monogram + wordmark lines.
    disc_cx, disc_cy, disc_r = MARGIN + 42, 128, 42
    draw.ellipse([disc_cx - disc_r, disc_cy - disc_r,
                  disc_cx + disc_r, disc_cy + disc_r],
                 outline=GOLD, width=4)
    mono_font = sans_bold(29)
    mono = 'KPN'
    mw = draw.textlength(mono, font=mono_font)
    draw.text((disc_cx - mw / 2, disc_cy - 19), mono, font=mono_font, fill=GOLD)
    head_x = MARGIN + 108
    _draw_tracked(draw, head_x, 92, 'KEBBI PROGRESSIVE YOUTH NETWORK',
                  sans_semibold(24), SAGE, 4)
    _draw_tracked(draw, head_x, 130, 'COMMUNITY VOICE',
                  sans_bold(41), GOLD, 7)
    draw.rectangle([MARGIN, 216, WIDTH - MARGIN, 218], fill=GOLD_MUTED)

    # Quotation mark above the words.
    draw.text((MARGIN - 6, 252), '\u201c', font=serif_bold(180), fill=GOLD)

    # The quote: serif, cream, sized down until it sits comfortably.
    body_text = (post.body or '').strip()
    quote_top = 486
    quote_bottom_limit = 936
    size = 68
    while size >= 32:
        font = serif(size)
        lines = _wrap(draw, body_text, font, CONTENT_W)
        line_height = int(size * 1.45)
        if len(lines) * line_height <= quote_bottom_limit - quote_top:
            break
        size -= 2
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
        draw.text((MARGIN, name_y), name[:60], font=sans_bold(40), fill=CREAM)
    block_y = name_y + 62
    if descriptor:
        draw.text((MARGIN, block_y), descriptor[:70],
                  font=serif_italic(33), fill=GOLD_SOFT)
        block_y += 52
    meta_bits = []
    if post.platform:
        meta_bits.append(post.get_platform_display())
    if post.post_date:
        meta_bits.append(post.post_date.strftime('%d %B %Y'))
    if getattr(post, 'format_label', ''):
        meta_bits.append(post.format_label)
    if meta_bits:
        _draw_tracked(draw, MARGIN, block_y, ' · '.join(meta_bits).upper(),
                      sans(25), SAGE_MUTED, 2)

    # Footer: hairline, motto left, address right, gold baseline.
    draw.rectangle([MARGIN, 1206, WIDTH - MARGIN, 1207], fill=DIVIDER)
    draw.text((MARGIN, 1236), 'One Voice, One Change',
              font=serif_italic(33), fill=GOLD)
    addr_font = sans_semibold(26)
    addr = 'kpn.com.ng'
    aw = draw.textlength(addr, font=addr_font)
    draw.text((WIDTH - MARGIN - aw, 1242), addr, font=addr_font, fill=SAGE)
    draw.rectangle([0, HEIGHT - 8, WIDTH, HEIGHT], fill=GOLD)

    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return ContentFile(buffer.getvalue())
