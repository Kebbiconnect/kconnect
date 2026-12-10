"""Article end sections (§47, owner 9 Dec 2026).

News articles used to be written with four headed paragraphs at the
END of the body — "What happened", "Where and when", "Why it matters"
and "Verification status". They now live in dedicated Campaign fields
rendered in their own boxes below the article.

This module is the tolerant parser the §47 backfill migration uses to
find those trailing blocks in old bodies (plain ``content`` text and
Editor.js ``content_json`` blocks) and move them into the fields, plus
the renderer the reverse migration uses to put them back. It is
deliberately conservative: a block counts only when at least two of
the four sections appear, in canonical order, as delimited headings,
consuming the whole tail of the body (an optional trailing
"Source: ..." line may follow them). Anything uncertain is left
byte-untouched — no article may lose text.
"""
import re
from html import escape, unescape

SECTION_FIELDS = ('what_happened', 'where_and_when', 'why_it_matters',
                  'verification_note')

SECTION_HEADINGS = {
    'what_happened': 'What happened',
    'where_and_when': 'Where and when',
    'why_it_matters': 'Why it matters',
    'verification_note': 'Verification status',
}

# Accepted heading spellings (after normalisation), per field.
_HEADING_VARIANTS = {
    'what_happened': {'what happened'},
    'where_and_when': {'where and when', 'where & when'},
    'why_it_matters': {'why it matters', 'why this matters'},
    'verification_note': {'verification status', 'verification'},
}

_TAG_RE = re.compile(r'<[^>]+>')
_SOURCE_RE = re.compile(r'^source:\s*\S+', re.IGNORECASE)


def _normalise_heading(text):
    """Reduce a candidate heading to its comparable form: tags and
    entities resolved, markdown emphasis stripped, trailing colon or
    full stop removed, whitespace collapsed, case folded."""
    text = _TAG_RE.sub('', unescape(text or ''))
    text = text.replace('**', '').replace('__', '').replace('*', '')
    text = ' '.join(text.split()).strip().rstrip(':').rstrip('.').strip()
    return text.casefold()


def _plain_text(text):
    """Body text with markup resolved, for comparing/storing sections."""
    return unescape(_TAG_RE.sub('', text or '')).strip()


def _heading_field(text):
    """The section field whose heading `text` is, or None."""
    normalised = _normalise_heading(text)
    for field, variants in _HEADING_VARIANTS.items():
        if normalised in variants:
            return field
    return None


def _inline_heading(unit):
    """Split a unit of the form 'Heading: rest of the text' (heading
    optionally markdown-bold) into (field, rest); (None, '') if the
    unit does not start with a delimited heading."""
    plain = _plain_text(unit)
    match = re.match(r'^\s*(.+?)\s*[:—–]\s+(.+)$', plain, re.DOTALL)
    if not match:
        return None, ''
    field = _heading_field(match.group(1))
    if field is None:
        return None, ''
    return field, match.group(2).strip()


def _parse_units(units):
    """Parse the trailing section block out of a list of text units
    (paragraphs or block texts). Returns (sections, start_index) where
    sections maps field -> text and units[start_index:] is exactly the
    block (excluding a trailing Source unit, which is reported via a
    negative-safe convention: the caller re-checks the tail), or
    (None, None) when no qualifying block is present.

    A qualifying block: >= 2 sections, in canonical order, each opened
    by a delimited heading (a standalone heading unit, an inline
    'Heading: text' unit, or a heading on the unit's first line) and
    holding exactly one unit of text — the owner's format is four
    paragraphs — consuming every unit from the start index to the end
    of the body (one trailing 'Source: ...' unit may follow the
    block). Anything else (extra prose after the sections, a section
    spilling over two paragraphs) is left untouched."""
    if not units:
        return None, None
    tail = list(units)
    source_unit = None
    if tail and _SOURCE_RE.match(_plain_text(tail[-1])):
        source_unit = tail.pop()
    if len(tail) < 2:
        return None, None

    def parse_from(start):
        sections = {}
        order = []
        current = None
        for unit in tail[start:]:
            field = _heading_field(unit)
            rest = ''
            if field is None:
                field, rest = _inline_heading(unit)
            if field is None and '\n' in unit:
                first, _, remainder = unit.partition('\n')
                first_field = _heading_field(first)
                if first_field is not None:
                    field, rest = first_field, remainder.strip()
            if field is not None:
                if field in sections:
                    return None
                if order and SECTION_FIELDS.index(field) < SECTION_FIELDS.index(order[-1]):
                    return None
                sections[field] = rest
                order.append(field)
                current = field
            elif current is None:
                return None
            elif sections[current]:
                # A second text unit for the same section: not the
                # owner's one-paragraph-per-section format — bail out
                # rather than guess where the block really ends.
                return None
            else:
                sections[current] = _plain_text(unit)
        if len(sections) >= 2 and order == sorted(order, key=SECTION_FIELDS.index):
            return sections
        return None

    for start in range(len(tail)):
        # Only try starts that look like a heading — anything earlier
        # is body text and must stay.
        probe = tail[start]
        if (_heading_field(probe) is None and _inline_heading(probe)[0] is None
                and not ('\n' in probe and _heading_field(probe.split('\n', 1)[0]) is not None)):
            continue
        sections = parse_from(start)
        if sections is not None:
            return sections, (start, source_unit)
    return None, None


def parse_content(content):
    """Parse the end sections out of a plain-text body. Returns
    (sections, new_content) or (None, None)."""
    if not content or not content.strip():
        return None, None
    units = [p for p in re.split(r'\n\s*\n', content.strip()) if p.strip()]
    sections, found = _parse_units(units)
    if sections is None:
        return None, None
    start, source_unit = found
    kept = units[:start]
    if source_unit is not None:
        kept.append(source_unit)
    return sections, '\n\n'.join(kept)


def _block_text(block):
    if not isinstance(block, dict):
        return None
    data = block.get('data') or {}
    text = data.get('text')
    return text if isinstance(text, str) else None


def parse_content_json(content_json):
    """Parse the end sections out of Editor.js blocks. Returns
    (sections, new_content_json) or (None, None)."""
    if not isinstance(content_json, dict):
        return None, None
    blocks = content_json.get('blocks')
    if not isinstance(blocks, list) or not blocks:
        return None, None
    texts = []
    for block in blocks:
        text = _block_text(block)
        if text is None:
            # A non-text block anywhere makes the tail ambiguous.
            texts.append(None)
        else:
            texts.append(text)
    if any(t is None for t in texts):
        return None, None
    sections, found = _parse_units(texts)
    if sections is None:
        return None, None
    start, _source = found
    new_json = dict(content_json)
    new_json['blocks'] = blocks[:start] + (
        [blocks[-1]] if _source is not None else [])
    return sections, new_json


def extract_end_sections(article):
    """Move an article's trailing end-section block into its fields.

    Returns True when the article was changed. Both body stores must
    agree on the section texts (after markup is resolved) before
    anything is stripped; on any doubt the article is left untouched.
    Operates on the model instance in memory — the caller saves."""
    from_json = None
    if isinstance(article.content_json, dict) and article.content_json.get('blocks'):
        from_json = parse_content_json(article.content_json)
    from_text = parse_content(article.content or '')
    if from_json is not None and from_json[0] is not None:
        sections, new_json = from_json
        if (article.content or '').strip():
            if from_text[0] is None:
                return False
            text_sections, new_content = from_text
            if not _sections_agree(sections, text_sections):
                return False
            article.content = new_content
        article.content_json = new_json
    elif from_text[0] is not None:
        sections, new_content = from_text
        article.content = new_content
    else:
        return False
    for field in SECTION_FIELDS:
        if sections.get(field):
            setattr(article, field, sections[field])
    return True


def _sections_agree(a, b):
    def norm(sections):
        return {f: ' '.join((sections.get(f) or '').split())
                for f in SECTION_FIELDS if sections.get(f)}
    return norm(a) == norm(b)


def render_sections_content(sections):
    """The canonical plain-text rendering of the sections (used by the
    reverse migration): a bold markdown heading paragraph per section."""
    parts = []
    for field in SECTION_FIELDS:
        text = (sections.get(field) or '').strip()
        if text:
            parts.append(f'**{SECTION_HEADINGS[field]}**\n\n{escape(text)}')
    return '\n\n'.join(parts)


def render_sections_blocks(sections):
    """The canonical Editor.js rendering: a bold heading paragraph
    block followed by the section text block, per section."""
    blocks = []
    for field in SECTION_FIELDS:
        text = (sections.get(field) or '').strip()
        if text:
            blocks.append({'type': 'paragraph',
                           'data': {'text': f'<b>{SECTION_HEADINGS[field]}</b>'}})
            blocks.append({'type': 'paragraph',
                           'data': {'text': escape(text)}})
    return blocks


def restore_end_sections(article):
    """Reverse of extract_end_sections: re-append the sections to both
    body stores (before a trailing Source line/block when present) and
    clear the fields. Returns True when the article was changed."""
    sections = {f: getattr(article, f) or '' for f in SECTION_FIELDS}
    if not any(sections.values()):
        return False
    rendered = render_sections_content(sections)
    content = (article.content or '').strip()
    if content:
        units = [p for p in re.split(r'\n\s*\n', content) if p.strip()]
        if units and _SOURCE_RE.match(_plain_text(units[-1])):
            units = units[:-1] + [rendered, units[-1]]
            article.content = '\n\n'.join(units)
        else:
            article.content = content + '\n\n' + rendered
    else:
        article.content = rendered
    if isinstance(article.content_json, dict) and article.content_json.get('blocks'):
        blocks = list(article.content_json['blocks'])
        new_blocks = render_sections_blocks(sections)
        if blocks and _SOURCE_RE.match(_plain_text(_block_text(blocks[-1]) or '')):
            blocks = blocks[:-1] + new_blocks + blocks[-1:]
        else:
            blocks = blocks + new_blocks
        article.content_json = dict(article.content_json, blocks=blocks)
    for field in SECTION_FIELDS:
        setattr(article, field, '')
    return True
