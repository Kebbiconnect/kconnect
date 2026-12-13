"""The drafting brain for the editorial assistant is Muse, the owner's
external personal agent. There is deliberately NO third-party AI provider,
API key or model call anywhere in this app.

Flow:
  1. The in-site worker discovers sources and runs deterministic maintenance.
     Drafting jobs (kind GENERATE) are left QUEUED for the brain.
  2. `manage.py brain_outbox` exports WAITING items as JSON.
  3. Muse reads the evidence, writes original drafts, and returns them.
  4. `manage.py brain_inbox` imports those drafts through submit_draft(),
     which applies exactly the same field validation, freshness checks and
     audit trail that any drafter is subject to.
  5. When the owner enables KPN_EDITORIAL_AUTO_PUBLISH, a validated brain
     draft for NEWS/OPPORTUNITY is published immediately by
     editorial.publish.publish_brain_item (article PUBLISHED / opportunity
     OPEN); otherwise it lands in REVIEW for a human decision, as before.
"""
import json
import re
from datetime import date
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import Audit, Item, Job
from .services import notify_ready, source_current

GENERATE_KINDS = ('NEWS', 'OPPORTUNITY', 'SIGNAL', 'VOICE', 'IMPACT', 'REPORT_EDIT', 'COMMUNITY_EDIT', 'CAPTION')

# Routing validation (Master Agent programme, 29 Nov 2026): each brain
# kind has exactly one publishing destination. Opportunity-only fields
# on a non-OPPORTUNITY draft mean the item was routed wrongly and are
# rejected as 'mixed_destination'. The check is scoped to VOICE and
# SIGNAL: those are the kinds whose drafts could plausibly be confused
# with an opportunity submission, and no existing passing test carries
# an opportunity-only field on another kind.
DESTINATION_BY_KIND = {
    'NEWS': 'newsroom article',
    'OPPORTUNITY': 'opportunities hub',
    'SIGNAL': 'future signal',
    'VOICE': 'community voice',
    'IMPACT': 'human impact files',
}
OPPORTUNITY_ONLY_FIELDS = ('application_link', 'provider', 'deadline')
MIXED_DESTINATION_KINDS = ('VOICE', 'SIGNAL')
SIGNAL_STRUCTURE_SECTIONS = ('Evidence:', 'Interpretation:', 'What is unknown:', 'What to watch:')
# Draft fields that legitimately carry non-string values.
LIST_FIELDS = ('lgas', 'tags')
BOOL_FIELDS = ('anonymous', 'is_summary', 'consent_confirmed')
REPORT_KINDS = ('REPORT_EDIT', 'COMMUNITY_EDIT')
# Harmless metadata a drafting brain commonly attaches (§55): tolerated
# and dropped, never stored, instead of rejecting the whole story.
# Anything else unknown still rejects (typo protection).
TOLERATED_METADATA_FIELDS = ('summary', 'excerpt', 'tags', 'image_caption',
                             'published_at', 'source_published_at')

ALLOWED = {
    # 'lga' (27 Nov 2026): the name of the Kebbi LGA the story is about,
    # taken from the evidence. It is stored on the article so the story
    # also appears on that LGA's public news page; omit it only when
    # the story is genuinely statewide with no specific LGA.
    # 'what_happened', 'where_and_when', 'why_it_matters' and
    # 'verification_note' (§47, owner 9 Dec 2026): the article's end
    # sections, submitted as fields — never written into the body.
    # 'video_url' (§57, owner 13 Dec 2026): one embedded video per
    # item, YouTube/TikTok/Facebook only (Instagram excluded);
    # validated + canonicalised in validate_draft, carried onto the
    # published record by editorial.publish.
    # 'source_name'/'source_url' (§55, 12 Dec 2026): the handover
    # instructs the news brain to store structured source fields for
    # the article's source button; the validator used to reject those
    # very fields and lose the whole story. They are accepted and
    # used at publish (draft source wins over the derived one).
    'NEWS': {'title', 'body', 'category', 'notes', 'image_url', 'image_base64', 'lga', 'lgas',
             'what_happened', 'where_and_when', 'why_it_matters', 'verification_note',
             'source_name', 'source_url', 'video_url', 'tags'},
    'OPPORTUNITY': {'title', 'body', 'provider', 'category', 'requirements', 'benefits', 'application_link', 'deadline', 'notes', 'video_url'},
    # SIGNAL (27 Nov 2026): a Future Signal analysis for /signals/. The
    # signal_* fields frame it as evidence-led analysis — never as
    # established fact or prediction.
    'SIGNAL': {'title', 'body', 'category', 'notes', 'image_url', 'image_base64', 'lga',
               'signal_category', 'signal_confidence', 'signal_observation', 'signal_horizon',
               'who_is_affected', 'why_it_matters', 'what_is_unknown',
               'signal_change_condition', 'what_to_watch',
               'source_name', 'source_url', 'video_url', 'tags'},
    # VOICE (27 Nov 2026): a Community Voice quote post for
    # /civic/community-voice/. Muse finds a public post by a Kebbi
    # State resident on Facebook, Instagram or Threads; 'body' is the
    # person's exact words (the quote), 'author' is their public name
    # or handle, 'platform' the network, 'location_details' where they
    # are based, and image_base64 is the screenshot of the original
    # post, cropped and laid out as the quote's evidence image.
    'VOICE': {'title', 'body', 'category', 'notes', 'image_url', 'image_base64', 'lga',
              'author', 'platform', 'location_details', 'why_it_matters',
              'anonymous', 'anonymous_label', 'post_date', 'context', 'is_summary',
              'source_name', 'source_url', 'video_url'},
    # IMPACT (29 Nov 2026): a Human Impact File for /impact/stories/.
    # Mirrors the SIGNAL field shape plus the impact framing fields the
    # StoryProfile honestly supports, and the consent declaration:
    # consent_confirmed must be true and consent_basis non-empty, or
    # the draft is rejected with 'impact_consent_required'.
    'IMPACT': {'title', 'body', 'category', 'notes', 'image_url', 'image_base64', 'lga',
               'why_it_matters', 'who_is_affected', 'what_is_unknown', 'what_to_watch',
               'who_contributed', 'impact_category',
               'consent_confirmed', 'consent_basis',
               'source_name', 'source_url', 'video_url', 'tags'},
    'REPORT_EDIT': {'title', 'content', 'notes'},
    'COMMUNITY_EDIT': {'title', 'what_happened', 'who_was_involved', 'why_is_it_important', 'notes'},
    'CAPTION': {'title', 'body', 'notes'},
}


def resolve_lga(raw):
    """Resolve a brain-supplied LGA name to the LGA record, or None.

    Matches the directory name case-insensitively, its slug form, and
    the reversed Wasagu/Danko word order. Returns None for blank input;
    callers that require a real LGA treat an unmatched non-blank value
    as an error."""
    value = str(raw or '').strip()
    if not value:
        return None
    # §55: "Birnin Kebbi LGA" / "Suru Local Government Area" are the
    # natural spellings a drafter uses; the suffix is not part of the
    # directory name and must not reject the story.
    value = re.sub(r'\s+(lga|local\s+government(\s+area)?|local\s+govt\.?)$',
                   '', value, flags=re.IGNORECASE).strip()
    from django.utils.text import slugify

    from leadership.models import LGA

    wanted = slugify(value)
    for lga in LGA.objects.all():
        if slugify(lga.name) == wanted:
            return lga
    if wanted == 'danko-wasagu':
        return LGA.objects.filter(name__iexact='Wasagu/Danko').first()
    return None

# Draft categories must be REAL backend categories. News uses
# campaigns.Campaign.CATEGORY_CHOICES; opportunities use
# core.Opportunity.CATEGORY_CHOICES. They are different lists: 'GENERAL'
# is a news category only, and sending it for an opportunity made the
# human handoff fail with "Select an existing opportunity category."
# Aliases normalise the spellings a drafter is most likely to use.
NEWS_CATEGORY_ALIASES = {
    'GOVERNMENT': 'GOVERNANCE',
    'GOVERNMENT & GOVERNANCE': 'GOVERNANCE',
    'MARKETS & BUSINESS': 'MARKETS',
    'TRADITIONAL INSTITUTIONS': 'TRADITIONAL',
    'HUMAN INTEREST': 'HUMAN_INTEREST',
}
OPPORTUNITY_CATEGORY_ALIASES = {
    'SCHOLARSHIPS': 'SCHOLARSHIP',
    'SCHOLARSHIPS & EDUCATION': 'SCHOLARSHIP',
    'EDUCATION': 'SCHOLARSHIP',
    'GRANTS': 'GRANT',
    'GRANTS & FUNDING': 'GRANT',
    'FUNDING': 'GRANT',
    'JOBS': 'JOB',
    'JOBS & EMPLOYMENT': 'JOB',
    'EMPLOYMENT': 'JOB',
    'INTERNSHIPS': 'INTERNSHIP',
    'SKILLS & TRAINING': 'TRAINING',
    'TRAINING PROGRAMME': 'TRAINING',
    'FELLOWSHIPS': 'FELLOWSHIP',
    'FELLOWSHIPS & LEADERSHIP': 'FELLOWSHIP',
    'LEADERSHIP': 'FELLOWSHIP',
    'VOLUNTEER OPPORTUNITIES': 'VOLUNTEER',
    'EMPOWERMENT PROGRAMS': 'EMPOWERMENT',
    'EMPOWERMENT PROGRAMMES': 'EMPOWERMENT',
}

# §55: ~10 MB of binary image data. Publishing downscales anything
# over the 5 MB attach limit, so a large camera photo must be able
# to arrive instead of rejecting the story.
MAX_IMAGE_BASE64_CHARS = 14_000_000


def _normalise_category(kind, raw):
    """Return the real backend category for a draft, or raise.

    §55: accept the category as a human writes it — the choice LABEL
    ("Government & Governance", "Human Interest"), slash/and variants
    ("Government/Governance") — not only the stored value. Rejecting
    a valid story over label-vs-value spelling helped nobody."""
    value = ' '.join(str(raw or '').strip().upper().split())
    value = re.sub(r'\s*/\s*', ' & ', value)
    value = re.sub(r'\s+AND\s+', ' & ', value)
    if kind == 'NEWS':
        from campaigns.models import Campaign
        choices = dict(Campaign.CATEGORY_CHOICES)
        aliases = NEWS_CATEGORY_ALIASES
        if not value:
            return 'GENERAL'
    else:
        from core.models import Opportunity
        choices = dict(Opportunity.CATEGORY_CHOICES)
        aliases = OPPORTUNITY_CATEGORY_ALIASES
        if not value:
            raise BrainError('invalid_category')
    labels = {label.upper(): code for code, label in choices.items()}
    value = aliases.get(value, labels.get(value, value))
    if value not in choices:
        raise BrainError('invalid_category',
                         detail=f'category {raw!r} is not a real category')
    return value


# §60: plain-English messages for the editorial desk UI. The desk
# used to show the raw code ("Publishing failed:
# image_attach_failed"); the API keeps the stable code, humans
# get basic English.
PUBLISH_ERROR_MESSAGES = {
    'image_attach_failed': (
        'Publishing failed: the story image could not be saved. '
        'The story is still in the desk — please try again, or '
        'replace the image and retry.'),
    'image_download_failed': (
        'Publishing failed: the story image could not be '
        'downloaded from its source. The story is still in the '
        'desk — please try again, or replace the image and retry.'),
    'image_base64_undecodable': (
        'Publishing failed: the attached image data could not be '
        'read. The story is still in the desk — please replace '
        'the image and retry.'),
    'image_invalid': (
        'Publishing failed: the attached file is not a readable '
        'image. The story is still in the desk — please replace '
        'the image and retry.'),
    'image_too_large': (
        'Publishing failed: the story image is too large. The '
        'story is still in the desk — please use a smaller image '
        'and retry.'),
    'possible_duplicate': (
        'Publishing held: this story looks like a duplicate of a '
        'story already published. Please check before publishing.'),
    'consent_required': (
        'Publishing held: consent evidence is required before '
        'this story can be published.'),
}


def publish_error_message(code):
    return PUBLISH_ERROR_MESSAGES.get(
        code,
        'Publishing failed and nothing was changed. The story is '
        'still in the desk — please try again.')


class BrainError(Exception):
    """Stable rejection code, plus an optional human/brain-readable
    detail and extra response fields (§55) so the submitting brain
    can act on the rejection instead of guessing."""

    def __init__(self, code, detail='', extra=None):
        self.code = code
        self.detail = detail
        self.extra = extra or {}
        super().__init__(code)


def redact(text):
    """Remove common contact patterns from report evidence before export."""
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[EMAIL REDACTED]', text)
    return re.sub(r'(?<!\w)(?:\+?234|0)[\d ()-]{9,15}(?!\w)', '[PHONE REDACTED]', text)


def _redacted(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redacted(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redacted(v) for v in value]
    return value


def brain_may_draft(item):
    """Report wording drafts stay off until the owner enables them."""
    if item.kind in REPORT_KINDS:
        return bool(settings.KPN_EDITORIAL_REPORT_DRAFTING_ENABLED)
    return item.kind in GENERATE_KINDS


def waiting_items(limit=20):
    """Serialisable list of WAITING items the brain may draft now."""
    rows = (
        Item.objects.filter(state='WAITING', kind__in=GENERATE_KINDS)
        .select_related('source')
        .order_by('created_at', 'pk')[: max(1, min(int(limit), 100))]
    )
    result = []
    for item in rows:
        if not brain_may_draft(item):
            continue
        original = item.original
        if item.kind in REPORT_KINDS:
            original = _redacted(original)
        result.append({
            'item_id': item.pk,
            'key': item.key,
            'kind': item.kind,
            'title': item.title,
            'version': item.version,
            'source_url': item.source_url,
            'source_name': item.source.name if item.source_id else '',
            'allowed_fields': sorted(ALLOWED[item.kind]),
            'original': original,
        })
    return result


def validate_draft(item, result):
    """The exact drafting rules any brain output must satisfy."""
    if not isinstance(result, dict):
        raise BrainError('invalid_draft_object')
    # Routing validation: an opportunity-only field on a VOICE or
    # SIGNAL draft means the item was routed to the wrong destination.
    if item.kind in MIXED_DESTINATION_KINDS:
        for field in OPPORTUNITY_ONLY_FIELDS:
            if str(result.get(field) or '').strip():
                raise BrainError('mixed_destination')
    # §55: harmless metadata is dropped, JSON nulls for optional
    # fields mean "absent" — neither may lose a valid story.
    for field in TOLERATED_METADATA_FIELDS:
        # §58: 'tags' is a real stored field for NEWS/SIGNAL/IMPACT
        # (sports stories carry the Sports tag); for other kinds it
        # stays tolerated metadata, dropped as before (§55).
        if field == 'tags' and item.kind in ('NEWS', 'SIGNAL', 'IMPACT'):
            continue
        result.pop(field, None)
    for field, value in list(result.items()):
        if value is None:
            result[field] = [] if field in LIST_FIELDS else ''
    allowed = ALLOWED[item.kind]
    unknown = set(result) - allowed
    if unknown:
        raise BrainError(
            'invalid_draft_fields',
            detail='unknown draft fields: ' + ', '.join(sorted(unknown)))
    for field, value in result.items():
        if field in LIST_FIELDS:
            if (not isinstance(value, list)
                    or any(not isinstance(v, str) or len(v) > 200 for v in value)):
                raise BrainError('invalid_draft_fields')
            continue
        if field in BOOL_FIELDS:
            if not isinstance(value, (bool, str)):
                raise BrainError('invalid_draft_fields')
            continue
        if not isinstance(value, str):
            raise BrainError('invalid_draft_fields')
        limit = MAX_IMAGE_BASE64_CHARS if field == 'image_base64' else 20000
        if len(value) > limit:
            raise BrainError('invalid_draft_fields')
    required = {'REPORT_EDIT': 'content', 'COMMUNITY_EDIT': 'what_happened'}.get(item.kind, 'body')
    if not result.get(required, '').strip() or not result.get('title', '').strip() or len(result['title']) > 300:
        raise BrainError('missing_draft_content')
    if item.kind in ('NEWS', 'OPPORTUNITY', 'SIGNAL', 'IMPACT'):
        # Normalise in place so the stored draft always carries a real
        # backend category (this is what the publish/handoff step checks).
        # A SIGNAL or IMPACT carries a news category, like a news story.
        result['category'] = _normalise_category(
            'NEWS' if item.kind in ('SIGNAL', 'IMPACT') else item.kind,
            result.get('category', ''))
    if item.kind in ('NEWS', 'SIGNAL', 'IMPACT'):
        # §58 tags: names normalised (trimmed, deduped by slug form,
        # "sports" always stored as "Sports"); a SPORTS-category
        # story always carries the Sports tag in its draft, even if
        # the brain forgot it. Publishing applies them to the article.
        seen, tags = set(), []
        for raw in result.get('tags') or []:
            name = ' '.join(str(raw).split())[:60]
            key = name.casefold()
            if not name or key in seen:
                continue
            seen.add(key)
            tags.append('Sports' if key == 'sports' else name)
        if result.get('category') == 'SPORTS' and 'sports' not in seen:
            tags.insert(0, 'Sports')
        result['tags'] = tags[:10]
    if item.kind in ('NEWS', 'SIGNAL', 'IMPACT', 'VOICE'):
        # §55: an http:// photo URL is still the story's real photo;
        # publishing fetches it (https upgrade tried first). Only
        # non-web schemes / overlong URLs reject.
        image_url = result.get('image_url', '').strip()
        if image_url and (not image_url.startswith(('https://', 'http://'))
                          or len(image_url) > 1000):
            raise BrainError('invalid_image_url')
        source_url = result.get('source_url', '').strip()
        if source_url and (not source_url.startswith(('https://', 'http://'))
                           or len(source_url) > 1000):
            raise BrainError('invalid_source_url')
        if source_url:
            result['source_url'] = source_url
        if result.get('source_name'):
            result['source_name'] = result['source_name'].strip()[:200]
    if item.kind in ('NEWS', 'OPPORTUNITY', 'SIGNAL', 'VOICE', 'IMPACT'):
        # Video link (§57): common spellings accepted and stored
        # canonical; Instagram / other sites / malformed links
        # reject with a stable code + plain detail the brain can
        # act on (§55), never a silent drop.
        from core.video import VideoError, parse_video_url
        try:
            ref = parse_video_url(result.get('video_url', ''))
        except VideoError as exc:
            raise BrainError(exc.code, detail=exc.message)
        result['video_url'] = ref.canonical_url if ref else ''
    if item.kind in ('NEWS', 'SIGNAL', 'IMPACT'):
        # LGA tagging (owner, 27 Nov 2026): when the draft names an LGA
        # it must be a real Kebbi LGA; the stored draft carries the
        # directory's canonical name so publishing can link the article
        # to that LGA's news page.
        lga_raw = result.get('lga', '').strip()
        if lga_raw:
            lga = resolve_lga(lga_raw)
            if lga is None:
                raise BrainError('invalid_lga', detail=f'LGA {lga_raw!r} is not in the Kebbi directory')
            result['lga'] = lga.name
    if item.kind == 'NEWS' and result.get('lgas'):
        # Multi-LGA tagging (29 Nov 2026): each additional LGA name must
        # resolve to a real directory LGA; the stored draft carries the
        # canonical names so publishing can add ArticleLocation rows.
        resolved = []
        for raw_name in result['lgas']:
            lga = resolve_lga(raw_name)
            if lga is None:
                raise BrainError('invalid_lga', detail=f'LGA {raw_name!r} is not in the Kebbi directory')
            if lga.name not in resolved:
                resolved.append(lga.name)
        result['lgas'] = resolved
    if item.kind == 'SIGNAL':
        # Future Signal framing rules: a real theme (when set), a real
        # confidence level (when set), and an observation — a signal
        # without "what we are seeing" is not a signal.
        from story_intelligence.models import StoryProfile

        signal_category = result.get('signal_category', '').strip().upper()
        if signal_category and signal_category not in dict(StoryProfile.SIGNAL_CATEGORY_CHOICES):
            raise BrainError('invalid_signal_category')
        result['signal_category'] = signal_category
        signal_confidence = result.get('signal_confidence', '').strip().upper()
        if signal_confidence and signal_confidence not in dict(StoryProfile.SIGNAL_CONFIDENCE_CHOICES):
            raise BrainError('invalid_signal_confidence')
        result['signal_confidence'] = signal_confidence
        if not result.get('signal_observation', '').strip():
            raise BrainError('missing_signal_observation')
        # Signal structure (29 Nov 2026): the body must carry the four
        # labelled sections, so observation, interpretation and the
        # unknowns are never blended into one undifferentiated text.
        body_folded = result.get('body', '').casefold()
        for section in SIGNAL_STRUCTURE_SECTIONS:
            if section.casefold() not in body_folded:
                raise BrainError('signal_structure_incomplete')
    if item.kind == 'VOICE':
        # Community Voice quote rules: the words must be attributed to
        # a real public author on a real platform, placed where they
        # are based, under a real report category. An anonymous voice
        # (29 Nov 2026) needs no author: publishing falls back to the
        # approved anonymous label. The original post must be linked:
        # a voice item with no source URL cannot be published.
        from core.models import CommunityReport

        original = item.original if isinstance(item.original, dict) else {}
        if not (item.source_url or original.get('source_url')
                or result.get('source_url')):
            raise BrainError('missing_voice_source')
        anonymous = result.get('anonymous')
        is_anonymous = anonymous is True or str(anonymous or '').strip().lower() == 'true'
        result['anonymous'] = is_anonymous
        summary = result.get('is_summary')
        result['is_summary'] = summary is True or str(summary or '').strip().lower() == 'true'
        if not is_anonymous and not str(result.get('author', '') or '').strip():
            raise BrainError('missing_voice_author')
        post_date = str(result.get('post_date', '') or '').strip()
        if post_date:
            try:
                date.fromisoformat(post_date)
            except ValueError:
                raise BrainError('invalid_post_date')
            result['post_date'] = post_date
        platform = result.get('platform', '').strip().upper()
        if platform not in ('FACEBOOK', 'INSTAGRAM', 'THREADS'):
            raise BrainError('invalid_voice_platform')
        result['platform'] = platform
        if not result.get('location_details', '').strip():
            raise BrainError('missing_voice_location')
        category = result.get('category', '').strip().upper() or 'COMMUNITY'
        if category not in dict(CommunityReport.CATEGORY_CHOICES):
            raise BrainError('invalid_category')
        result['category'] = category
        lga_raw = result.get('lga', '').strip()
        if lga_raw:
            lga = resolve_lga(lga_raw)
            if lga is None:
                raise BrainError('invalid_lga', detail=f'LGA {lga_raw!r} is not in the Kebbi directory')
            result['lga'] = lga.name
    if item.kind == 'IMPACT':
        # Human Impact consent gate (29 Nov 2026): a brain impact draft
        # must declare that consent was confirmed and on what basis,
        # mirroring the story_intelligence consent guard at publish.
        consent = result.get('consent_confirmed')
        consent_ok = consent is True or str(consent or '').strip().lower() == 'true'
        if not consent_ok or not str(result.get('consent_basis', '') or '').strip():
            raise BrainError('impact_consent_required')
        result['consent_confirmed'] = True
        impact_category = str(result.get('impact_category', '') or '').strip().upper()
        if impact_category:
            from story_intelligence.models import StoryProfile
            if impact_category not in dict(StoryProfile.IMPACT_CATEGORY_CHOICES):
                raise BrainError('invalid_impact_category')
        result['impact_category'] = impact_category
        lga_raw = str(result.get('lga', '') or '').strip()
        if lga_raw:
            lga = resolve_lga(lga_raw)
            if lga is None:
                raise BrainError('invalid_lga', detail=f'LGA {lga_raw!r} is not in the Kebbi directory')
            result['lga'] = lga.name
    if item.kind == 'OPPORTUNITY':
        if not result.get('provider', '').strip():
            raise BrainError('missing_provider')
        deadline = result.get('deadline', '').strip()
        if deadline:
            # §55: an ISO datetime ("2027-03-01T23:59:00+01:00") is
            # the same deadline; normalise to its date instead of
            # rejecting. Free-text dates still reject.
            try:
                parsed = date.fromisoformat(deadline[:10])
                if len(deadline) > 10 and deadline[10] not in ('T', ' '):
                    raise ValueError('not an ISO date')
            except ValueError:
                raise BrainError('invalid_deadline',
                                 detail='deadline must be ISO YYYY-MM-DD')
            result['deadline'] = parsed.isoformat()
            if parsed < timezone.localdate():
                raise BrainError('deadline_passed')
        if result.get('application_link'):
            original = item.original if isinstance(item.original, dict) else {}
            links = original.get('application_links', [])
            supplied = {link.get('url') for link in links if isinstance(link, dict)} if isinstance(links, list) else set()
            supplied.add(original.get('source_url', ''))
            supplied.add(item.source_url or '')
            if result['application_link'] not in supplied:
                raise BrainError('unsupported_application_link')
    if item.kind == 'CAPTION' and len(result.get('body', '')) > 1000:
        raise BrainError('caption_too_long')
    return result


@transaction.atomic
def submit_draft(item_id, result, version):
    """Accept one brain-written draft. Mirrors the worker's old safeguards:
    the item must still be WAITING, at the exported version, and — for
    reports — the underlying report must not have changed since export."""
    item = Item.objects.select_for_update().filter(pk=item_id).first()
    if item is None:
        raise BrainError('item_not_found')
    if item.state != 'WAITING':
        raise BrainError('item_not_waiting')
    if item.version != version:
        raise BrainError('item_changed_reload')
    if not brain_may_draft(item):
        raise BrainError('report_drafting_not_enabled')
    if not source_current(item):
        raise BrainError('stale_report')
    if item.kind == 'CAPTION' and (not item.article_id or item.article.status != 'PUBLISHED'):
        raise BrainError('article_not_published')
    validate_draft(item, result)
    item.draft = result
    item.title = result['title']
    item.state = 'REVIEW'
    item.version += 1
    item.save()
    Job.objects.filter(item=item, kind='GENERATE', state__in=['QUEUED', 'BLOCKED']).update(state='DONE', error_code='')
    Audit.objects.create(item=item, action='CLAUDE_DRAFT_READY', detail={'brain': 'claude-external-agent'})
    # Owner-enabled auto-publish: a validated NEWS/OPPORTUNITY draft goes
    # straight to the website. The result rides back on the item so the
    # Brain API can report the live URL (or the failure code) to Muse.
    from .publish import maybe_auto_publish
    publish_result = maybe_auto_publish(item)
    item._publish_result = publish_result
    # Notify a human only when the item is genuinely waiting in REVIEW —
    # not when it published, and not when the duplicate guard dismissed it.
    if item.state == 'REVIEW':
        notify_ready(item)
    return item


def submit_candidate(payload):
    """Register a story/opportunity that Muse found outside the site's own
    sources (news sites, Facebook/social posts, official pages), together
    with Muse's draft. The item is created from the supplied evidence and
    the draft passes through the exact same validation as submit_draft.
    It lands in human REVIEW, unless the owner has enabled
    KPN_EDITORIAL_AUTO_PUBLISH, in which case submit_draft publishes it
    immediately (see editorial.publish).

    payload = {kind: 'NEWS'|'OPPORTUNITY'|'SIGNAL'|'VOICE', title, source_url, source_name,
               text, draft: {...}} — the NEWS/SIGNAL draft may also carry
               image_url (https) or image_base64 for the featured image;
               a VOICE draft carries image_base64 (the post screenshot).
    Duplicate source URLs are rejected.
    """
    import hashlib

    from .fetch import canonical

    if not isinstance(payload, dict):
        raise BrainError('malformed_candidate')
    kind = payload.get('kind')
    if kind not in ('NEWS', 'OPPORTUNITY', 'SIGNAL', 'VOICE', 'IMPACT'):
        raise BrainError('kind_not_allowed')
    title = payload.get('title')
    text = payload.get('text')
    if not isinstance(title, str) or not title.strip() or len(title) > 300:
        raise BrainError('invalid_title')
    if not isinstance(text, str) or not text.strip():
        raise BrainError('invalid_evidence')
    # §55: evidence is the scraped source text, not editorial content;
    # a long source article must not reject the story. Truncate.
    text = text[:20000]
    raw_url = str(payload.get('source_url', '') or '').strip()
    # §55: a source on an http:// (or scheme-less) URL is still a real
    # source; canonicalise its https form instead of rejecting.
    if raw_url and '://' not in raw_url:
        raw_url = 'https://' + raw_url
    if raw_url.lower().startswith('http://'):
        raw_url = 'https://' + raw_url[7:]
    try:
        url = canonical(raw_url)
    except Exception:
        raise BrainError('invalid_source_url')
    if not url:
        raise BrainError('invalid_source_url')
    key = 'brain:' + hashlib.sha256(url.encode()).hexdigest()[:40]
    existing = Item.objects.filter(key=key).first()
    if existing is not None and existing.state != 'DISMISSED':
        raise BrainError(
            'duplicate_candidate',
            detail=f'already tracked as item {existing.pk} '
                   f'({existing.state}); repair it via publish-item',
            extra={'item_id': existing.pk, 'state': existing.state})
    # The same story can arrive from a different source with a different
    # URL: reject when the title (or, for opportunities, the application
    # link) already matches something live or already tracked.
    from .publish import duplicate_conflict
    draft_in = payload.get('draft') or {}
    if not isinstance(draft_in, dict):
        raise BrainError('invalid_draft_object')
    level, match = duplicate_conflict(
        kind, str(draft_in.get('title') or title),
        application_link=str(draft_in.get('application_link') or ''),
        source_url=url, body=str(draft_in.get('body') or ''),
        exclude_item_pk=existing.pk if existing is not None else None)
    if level == 'exact':
        raise BrainError('duplicate_candidate',
                         detail=f'duplicate of: {match}',
                         extra={'duplicate_of': match})
    # §55: opportunity evidence may carry the application links the
    # brain copied from the provider page; without them a distinct
    # apply link could never validate on submit-item.
    application_links = []
    for link in payload.get('application_links') or []:
        link_url = link.get('url') if isinstance(link, dict) else link
        if isinstance(link_url, str) and link_url.strip():
            application_links.append({'url': link_url.strip()})
    original = {
        'title': title.strip(),
        'text': text,
        'source_url': url,
        'source_name': str(payload.get('source_name', '') or '')[:200],
        'links': [url],
        'application_links': application_links,
        'found_by': 'claude-external-search',
    }
    with transaction.atomic():
        if existing is not None:
            # §55: a DISMISSED item must not block its source forever;
            # revive the row for the fresh submission.
            item = existing
            item.kind = kind
            item.title = title.strip()
            item.source_url = url
            item.original = original
            item.draft = {}
            item.article = None
            item.opportunity = None
            item.state = 'WAITING'
            item.version += 1
            item.save()
        else:
            item = Item.objects.create(key=key, kind=kind, title=title.strip(),
                                       source_url=url, original=original)
        return submit_draft(item.pk, payload.get('draft'), item.version)
