"""Direct publishing for Muse's brain items (owner decision 2026-10-30).

Until v2.3 every brain draft landed in human REVIEW and only a person could
hand it off. Nasiru, the Director of Media, changed that rule: when
KPN_EDITORIAL_AUTO_PUBLISH is on, a validated brain draft is published
immediately (NEWS -> Campaign PUBLISHED, OPPORTUNITY -> Opportunity OPEN),
because scheduled runs happen while he is away and review delays made
time-sensitive posts late. He corrects published items afterwards with the
newsroom edit/delete tools, which v2.4 also opens to editors for published
articles.

Safeguards that remain:
- Only items whose draft passed editorial.brain.validate_draft can publish.
- Synthetic test items can never publish.
- Opportunities re-check provider, real backend category, a canonical
  HTTPS application link taken from the evidence, and a future ISO
  deadline, exactly like the human handoff did.
- Authorship is a system pick: the verified Director of Media user (the
  owner), falling back to a verified editor, then a superuser. Public
  pages never show that person: they show only the reporter credit
  ("KPN Editorial Team").
- An image that was supplied but cannot be attached blocks the publish
  cleanly (owner rule, 7 Dec 2026: news must carry a real image, never
  go out imageless because an upload died; §49, 10 Dec 2026): the
  publish raises a stable BrainError code, the whole transaction rolls
  back, and the item stays in REVIEW with its draft intact for retry.
  Before §49 a storage failure inside _attach_image escaped unhandled:
  publish-item returned a 500 and auto-publish-on-submit rolled back
  the submission itself, losing the story.
"""
import base64
import hashlib
import binascii
import io
import logging
import re
from datetime import date
from difflib import SequenceMatcher

import requests

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.html import escape

from .brain import BrainError, resolve_lga, validate_draft
from .fetch import FetchError, canonical
from .models import Audit, Job
from .services import unique_slug

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_EXTENSIONS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}


def auto_publish_enabled():
    return bool(getattr(settings, 'KPN_EDITORIAL_AUTO_PUBLISH', False))


def _original(item):
    """The item's original-evidence dict, or {} when the stored JSON
    is not an object (defensive: a malformed original must produce a
    clean publish outcome, never an AttributeError crash — §49)."""
    return item.original if isinstance(item.original, dict) else {}


def _norm_title(value):
    return ' '.join(re.findall(r'\w+', (value or '').casefold()))


def _norm_link(value):
    return (value or '').strip().rstrip('/').casefold()


def duplicate_conflict(kind, title, application_link='', exclude_item_pk=None,
                       source_url='', body=''):
    """Duplicate guard (owner request 2026-10-30: never publish the same
    story or opportunity twice). Returns (level, match_title):
    - 'exact': the same item is already live or already tracked — an
      identical normalised title, a title that is almost identical
      (>= 0.92 similar), or, for opportunities, the same application link.
    - 'possible': a very similar title exists (0.85-0.92) — too close to
      publish blind, but a human should decide.
    - '': no conflict found.
    Checks published articles / hub opportunities AND other editorial
    items of the same kind, so the same story arriving from two different
    sources (different URLs) is still caught."""
    from campaigns.models import Campaign
    from core.models import Opportunity
    from .models import Item

    if kind == 'VOICE':
        # Checked before the title-length guard: a voice duplicate is
        # identified by its source URL or quote text, not its title.
        from core.models import CommunityVoicePost
        wanted_link = _norm_link(source_url)
        wanted_body = _norm_title(body)
        for post in CommunityVoicePost.objects.order_by('-created_at')[:300]:
            if wanted_link and _norm_link(post.source_url) == wanted_link:
                return 'exact', post.title
            if wanted_body and _norm_title(post.body) == wanted_body:
                return 'exact', post.title
    clean = _norm_title(title)
    if len(clean) < 12:
        return '', ''
    best = ('', '', 0.0)

    def consider(match_title):
        nonlocal best
        other = _norm_title(match_title)
        if not other:
            return
        if other == clean:
            best = ('exact', match_title, 1.0)
            return
        ratio = SequenceMatcher(None, clean, other).ratio()
        if ratio > best[2]:
            best = ('exact' if ratio >= 0.92 else 'possible' if ratio >= 0.85 else '', match_title, ratio)

    if kind in ('NEWS', 'SIGNAL', 'IMPACT'):
        for t in Campaign.objects.order_by('-created_at').values_list('title', flat=True)[:300]:
            consider(t)
            if best[0] == 'exact':
                return best[0], best[1]
    elif kind == 'VOICE':
        # Already checked above (source URL / quote text against
        # CommunityVoicePost); the tracked-items check below applies.
        pass
    else:
        link = _norm_link(application_link)
        rows = Opportunity.objects.order_by('-created_at').values('title', 'application_link')[:300]
        for row in rows:
            if link and _norm_link(row['application_link']) == link:
                return 'exact', row['title']
            consider(row['title'])
            if best[0] == 'exact':
                return best[0], best[1]
    # Only items that already carry a draft (REVIEW) or are live
    # (HANDED_OFF, or APPLIED — the terminal state a successful publish
    # has landed in since §31) count: a merely WAITING item must not
    # block this one — it will itself be caught by the article/hub
    # check when its turn comes.
    items = Item.objects.filter(kind=kind, state__in=('REVIEW', 'HANDED_OFF', 'APPLIED'))
    if exclude_item_pk:
        items = items.exclude(pk=exclude_item_pk)
    for t in items.order_by('-created_at').values_list('title', flat=True)[:300]:
        consider(t)
        if best[0] == 'exact':
            return best[0], best[1]
    return (best[0], best[1]) if best[0] else ('', '')


def _primary_lga(draft):
    """The article's primary LGA: the draft's "lga" when present, else
    the first of its "lgas" list, else None (a statewide story)."""
    primary = resolve_lga(draft.get('lga', ''))
    if primary is not None:
        return primary
    for name in draft.get('lgas') or []:
        resolved = resolve_lga(name)
        if resolved is not None:
            return resolved
    return None


def _additional_lga_rows(article, draft):
    """ArticleLocation rows (kind BRAIN) for every LGA in the draft
    beyond the article's primary LGA, so a multi-LGA story appears on
    each of its LGAs' news pages."""
    from intelligence.models import ArticleLocation
    primary_pk = article.lga_id
    seen = set()
    names = list(draft.get('lgas') or [])
    if draft.get('lga'):
        names.append(draft['lga'])
    for name in names:
        lga = resolve_lga(name)
        if lga is None or lga.pk == primary_pk or lga.pk in seen:
            continue
        seen.add(lga.pk)
        ArticleLocation.objects.get_or_create(
            article=article, lga=lga, defaults={'kind': 'BRAIN'})


def publishing_author():
    """The staff user brain-published articles are filed under."""
    from staff.models import User
    base = User.objects.filter(is_active=True, status='VERIFIED')
    for title in ('Director of Media & Communications',
                  'Assistant Director of Media & Communications',
                  'President', 'General Secretary'):
        user = base.filter(role_definition__title=title).order_by('pk').first()
        if user:
            return user
    return User.objects.filter(is_superuser=True, is_active=True).order_by('pk').first()


def _image_bytes(draft, source_url=''):
    """Return ((bytes, format), warning) for the draft's image, or
    (None, warning)."""
    encoded = (draft.get('image_base64') or '').strip()
    if encoded:
        # Brains commonly send a data: URI and/or line-wrapped base64;
        # accept both instead of failing the publish (§49).
        if encoded[:5].lower() == 'data:' and ',' in encoded:
            encoded = encoded.split(',', 1)[1]
        encoded = ''.join(encoded.split())
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            return None, 'image_base64_undecodable'
        return _checked_image(raw)
    url = (draft.get('image_url') or '').strip()
    if url:
        # §55: news CDNs commonly hotlink-protect photos — a bot
        # user-agent with no referer got 403s and the story sat in
        # REVIEW (live items 594/621 pattern). Fetch like a browser
        # coming from the source article; retry without referer, and
        # try the https form of an http URL.
        browser = {
            'User-Agent': ('Mozilla/5.0 (Linux; Android 13) '
                           'AppleWebKit/537.36 (KHTML, like Gecko) '
                           'Chrome/120.0 Mobile Safari/537.36'),
            'Accept': 'image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8',
        }
        attempts = []
        urls = [url]
        if url.lower().startswith('http://'):
            urls.insert(0, 'https://' + url[7:])
        for candidate in urls:
            if source_url:
                attempts.append((candidate, {**browser, 'Referer': source_url}))
            attempts.append((candidate, browser))
        for candidate, headers in attempts:
            try:
                response = requests.get(candidate, timeout=20, headers=headers)
                response.raise_for_status()
            except Exception:
                continue
            return _checked_image(response.content)
        return None, 'image_download_failed'
    return None, ''


def _checked_image(raw):
    """Validate a supplied photo; convert/downscale instead of
    rejecting a real photo (§55): GIF/BMP/TIFF and >5 MB camera
    photos are genuine story images, not errors. Only bytes that
    are not a readable image at all still fail."""
    if not raw or len(raw) > 20 * 1024 * 1024:
        return None, 'image_too_large'
    try:
        from PIL import Image
        probe = Image.open(io.BytesIO(raw))
        probe.verify()
        fmt = (probe.format or '').upper()
        image = Image.open(io.BytesIO(raw))
        image.seek(0)
        image.load()
    except Exception:
        return None, 'image_invalid'
    if fmt in IMAGE_EXTENSIONS and len(raw) <= MAX_IMAGE_BYTES:
        return (raw, fmt), ''
    try:
        has_alpha = image.mode in ('RGBA', 'LA') or (
            image.mode == 'P' and 'transparency' in image.info)
        if max(image.size) > 2400:
            image.thumbnail((2400, 2400))
        if has_alpha:
            out_fmt = 'PNG'
            converted = image.convert('RGBA')
        else:
            out_fmt = 'JPEG'
            converted = image.convert('RGB')
        quality = 88
        while True:
            buffer = io.BytesIO()
            if out_fmt == 'JPEG':
                converted.save(buffer, format='JPEG', quality=quality,
                               optimize=True)
            else:
                converted.save(buffer, format='PNG', optimize=True)
            data = buffer.getvalue()
            if len(data) <= MAX_IMAGE_BYTES:
                return (data, out_fmt), ''
            if out_fmt == 'JPEG' and quality > 55:
                quality -= 11
                continue
            if max(converted.size) <= 800:
                return None, 'image_too_large'
            converted.thumbnail((int(converted.width * 0.75),
                                 int(converted.height * 0.75)))
    except Exception:
        logger.exception('image conversion failed')
        return None, 'image_invalid'


def _draft_source(item, draft):
    """(source_url, source_name) for a brain article (§55): the
    draft's structured source fields win (that is what the handover
    tells the news brain to send); otherwise the item's evidence URL
    and the derived publisher name, as before."""
    from campaigns.source_backfill import name_from_url, source_name_for
    source_url = str(draft.get('source_url') or '').strip() \
        or str(item.source_url or _original(item).get('source_url', '') or '')
    source_url = source_url[:500]
    source_name = str(draft.get('source_name') or '').strip()[:200]
    if not source_name and source_url:
        source_name = source_name_for(item) or name_from_url(source_url)
    return source_url, source_name


def _attach_image(article, draft, source_url=''):
    """Attach the draft image as the article's featured image.

    Returns '' when attached or no image was supplied. When an image
    WAS supplied but cannot be attached — undecodable, download
    failed, invalid, oversized, or the media storage save itself
    fails — raises BrainError with a stable code (§49). The publish
    transaction rolls back, so no imageless article is left live and
    the item stays in REVIEW for a retry with a fixed image."""
    supplied = bool((draft.get('image_base64') or '').strip()
                    or (draft.get('image_url') or '').strip())
    found, warning = _image_bytes(draft, source_url=source_url)
    if found is None:
        if supplied:
            raise BrainError(warning or 'image_attach_failed')
        return ''
    raw, fmt = found
    from django.core.files.base import ContentFile
    # §60 root cause: the old name was the full article slug.
    # Long Future Signal/news titles slugify to 85-106 chars, so
    # 'campaigns/<slug>.jpg' exceeded featured_image's 100-char
    # field. Cloudinary storage truncated the name to 100 chars,
    # uploaded it (use_filename + unique suffix), and returned a
    # public_id LONGER than 100 chars; saving that to Postgres
    # then failed AFTER the upload — image_attach_failed with
    # orphan duplicate uploads on every retry, while Cloudinary
    # itself was healthy. A short content-hash name can never
    # overflow the field, whatever the title length.
    digest = hashlib.sha256(raw).hexdigest()[:24]
    name = f'story-{digest}.{IMAGE_EXTENSIONS[fmt]}'
    try:
        article.featured_image.save(name, ContentFile(raw), save=True)
    except Exception:
        logger.exception('featured image save failed for article %s',
                         article.slug)
        raise BrainError('image_attach_failed')
    return ''


@transaction.atomic
def publish_brain_item(item, overrides=None):
    """Publish one REVIEW brain item now. Returns a result dict:
    {published: True, kind, slug, url_path, image_warning} on success.
    Raises BrainError with a stable code when it cannot publish; the item
    is then left untouched in REVIEW so it can be fixed and retried."""
    if item.kind not in ('NEWS', 'OPPORTUNITY', 'SIGNAL', 'VOICE', 'IMPACT'):
        raise BrainError('kind_not_publishable')
    if item.state not in ('REVIEW', 'WAITING'):
        raise BrainError('item_not_publishable_state')
    if _original(item).get('synthetic'):
        raise BrainError('synthetic_not_publishable')
    draft = dict(item.draft or {})
    if overrides:
        if not isinstance(overrides, dict):
            raise BrainError('invalid_overrides')
        draft.update(overrides)
    if not draft.get('title') or not draft.get('body'):
        raise BrainError('missing_draft_content')
    # Re-validate the (possibly corrected) draft with the same rules the
    # brain had to pass: real backend category, ISO future deadline, etc.
    validate_draft(item, draft)

    # Duplicate guard: never publish the same story/opportunity twice.
    level, match = duplicate_conflict(
        item.kind, draft['title'],
        application_link=draft.get('application_link', ''),
        exclude_item_pk=item.pk,
        source_url=str(item.source_url or _original(item).get('source_url', '') or ''),
        body=draft.get('body', ''))
    if level == 'exact':
        item.state = 'DISMISSED'
        item.version += 1
        item.save()
        Audit.objects.create(item=item, action='CLAUDE_DUPLICATE_DISMISSED',
                             detail={'kind': item.kind, 'duplicate_of': match})
        return {'published': False, 'duplicate': True, 'duplicate_of': match}
    if level == 'possible':
        # Still held for a human (§55 does not weaken the guard), but
        # the brain is told what it resembles so it can report or
        # re-angle instead of guessing.
        raise BrainError('possible_duplicate',
                         detail=f'possible duplicate of: {match}',
                         extra={'duplicate_of': match})

    if item.kind == 'NEWS':
        author = publishing_author()
        if author is None:
            raise BrainError('no_publishing_author')
        from campaigns.models import Campaign
        from campaigns.source_backfill import name_from_url, source_name_for
        paragraphs = [p.strip() for p in draft['body'].split('\n') if p.strip()]
        source_url, source_name = _draft_source(item, draft)
        source_line = f'Source: {source_url}'.strip()
        # v2.4.4: the source is stored in dedicated fields and rendered
        # as a link BUTTON on the article page — no more dead text line
        # inside the article blocks. The plain-text `content` fallback
        # keeps the text line for non-HTML surfaces.
        blocks = [{'type': 'paragraph', 'data': {'text': str(escape(p))}} for p in paragraphs]
        article = Campaign.objects.create(
            author=author, title=draft['title'],
            slug=unique_slug(Campaign, draft['title']),
            content=str(escape(draft['body'])) + ('\n\n' + str(escape(source_line)) if source_url else ''),
            content_json={'blocks': blocks},
            category=draft.get('category', 'GENERAL'),
            # LGA tagging (owner, 27 Nov 2026): the article's own lga
            # field is mirrored to an ArticleLocation row by the save
            # signal, so the story appears on that LGA's news page.
            # Multi-LGA (29 Nov 2026): the primary LGA is the draft's
            # "lga" when present, else the first of "lgas".
            lga=_primary_lga(draft),
            status='PUBLISHED', published_at=timezone.now(),
            approved_by=author, verification_status='DEVELOPING',
            reporter_credit='KPN_EDITORIAL',
            source_url=source_url,
            source_name=source_name,
            video_url=draft.get('video_url', ''),
            meta_description=_excerpt(draft['body']),
            # Article end sections (§47): stored as fields, rendered
            # in their own boxes below the article — never body text.
            what_happened=draft.get('what_happened', ''),
            where_and_when=draft.get('where_and_when', ''),
            why_it_matters=draft.get('why_it_matters', ''),
            verification_note=draft.get('verification_note', ''))
        article.apply_tag_names(draft.get('tags') or [])
        # KPN Media Phase 1: every published article carries a permanent
        # Story ID. Allocation runs inside this publish transaction; if
        # it fails, the whole publish rolls back and the item stays in
        # REVIEW, recoverable — the caller sees a stable error code.
        # KPN Media Phase 4: the Human Impact consent guard runs in the
        # same transaction, before allocation; a blocked publish rolls
        # back identically and the item stays in REVIEW.
        from story_intelligence.services import (
            ConsentRequiredError, allocate_story_id,
            ensure_consent_for_publish)
        try:
            ensure_consent_for_publish(article)
        except ConsentRequiredError:
            raise BrainError('consent_required')
        try:
            allocate_story_id(article)
            article.save(update_fields=['story_id'])
        except Exception:
            raise BrainError('story_id_allocation_failed')
        item.article = article
        _additional_lga_rows(article, draft)
        result = {'published': True, 'kind': 'NEWS', 'slug': article.slug,
                  'url_path': f'/campaigns/article/{article.slug}/',
                  'image_warning': _attach_image(article, draft, source_url=source_url)}
        # Owner (27 Nov 2026): all members get an app notification when
        # a new story is posted.
        from core.notifications import notify_all_members
        transaction.on_commit(lambda aid=article.pk, title=article.title, slug=article.slug: notify_all_members(
            'NEW_ARTICLE', 'New story on KPN', title,
            link=f'/campaigns/article/{slug}/', target_type='article', target_id=aid))
    elif item.kind == 'SIGNAL':
        author = publishing_author()
        if author is None:
            raise BrainError('no_publishing_author')
        from campaigns.models import Campaign
        from campaigns.source_backfill import name_from_url, source_name_for
        paragraphs = [p.strip() for p in draft['body'].split('\n') if p.strip()]
        source_url, source_name = _draft_source(item, draft)
        source_line = f'Source: {source_url}'.strip()
        blocks = [{'type': 'paragraph', 'data': {'text': str(escape(p))}} for p in paragraphs]
        article = Campaign.objects.create(
            author=author, title=draft['title'],
            slug=unique_slug(Campaign, draft['title']),
            content=str(escape(draft['body'])) + ('\n\n' + str(escape(source_line)) if source_url else ''),
            content_json={'blocks': blocks},
            category=draft.get('category', 'GENERAL'),
            lga=resolve_lga(draft.get('lga', '')),
            status='PUBLISHED', published_at=timezone.now(),
            approved_by=author, verification_status='DEVELOPING',
            reporter_credit='KPN_EDITORIAL',
            source_url=source_url,
            source_name=source_name,
            video_url=draft.get('video_url', ''),
            meta_description=_excerpt(draft['body']))
        from story_intelligence.services import (
            ConsentRequiredError, allocate_story_id,
            ensure_consent_for_publish)
        try:
            ensure_consent_for_publish(article)
        except ConsentRequiredError:
            raise BrainError('consent_required')
        try:
            allocate_story_id(article)
            article.save(update_fields=['story_id'])
        except Exception:
            raise BrainError('story_id_allocation_failed')
        article.apply_tag_names(draft.get('tags') or [])
        # Future Signal framing: the story profile carries the analysis
        # fields, kept separate from the article body so the public
        # page never blends observation, evidence and judgment.
        from story_intelligence.models import StoryProfile
        profile, _created = StoryProfile.objects.get_or_create(article=article)
        profile.kind = 'SIGNAL'
        profile.signal_observation = draft.get('signal_observation', '')
        profile.signal_category = draft.get('signal_category', '')
        profile.signal_confidence = draft.get('signal_confidence', '')
        profile.signal_horizon = draft.get('signal_horizon', '')
        profile.signal_change_condition = draft.get('signal_change_condition', '')
        profile.why_it_matters = draft.get('why_it_matters', '')
        profile.who_is_affected = draft.get('who_is_affected', '')
        profile.what_is_unknown = draft.get('what_is_unknown', '')
        profile.what_to_watch = draft.get('what_to_watch', '')
        profile.save()
        item.article = article
        # The web Future Signal surface is the hub at /signals/ (there
        # is no per-signal web detail page; the app reads the API
        # detail), so the reported path is the hub.
        result = {'published': True, 'kind': 'SIGNAL', 'slug': article.slug,
                  'url_path': '/signals/',
                  'image_warning': _attach_image(article, draft, source_url=source_url)}
        from core.notifications import notify_all_members
        transaction.on_commit(lambda aid=article.pk, title=article.title: notify_all_members(
            'NEW_SIGNAL', 'New Future Signal analysis', title,
            link='/signals/', target_type='article', target_id=aid))
    elif item.kind == 'VOICE':
        # Community Voice post (Master Agent programme, 29 Nov 2026):
        # an editorial CommunityVoicePost — a separate record from
        # CommunityReport — carrying the resident's own words, their
        # public attribution (or the approved anonymous label), a link
        # to the original post and a rendered quote card. VOICE never
        # auto-publishes: it reaches here only through the editorial
        # desk handoff or the owner's publish-item call. Since §31
        # (owner, 1 Dec 2026) a published voice notifies all members,
        # like every other published content type.
        from core.models import CommunityVoicePost
        from core.voice_cards import render_card

        anonymous = draft.get('anonymous')
        is_anonymous = anonymous is True or str(anonymous or '').strip().lower() == 'true'
        if is_anonymous:
            attribution = (str(draft.get('anonymous_label', '') or '').strip()
                           or 'A Kebbi resident')
        else:
            attribution = str(draft.get('author', '') or '').strip()
        summary = draft.get('is_summary')
        is_summary = summary is True or str(summary or '').strip().lower() == 'true'
        post_date = None
        if str(draft.get('post_date', '') or '').strip():
            post_date = date.fromisoformat(str(draft['post_date']).strip())
        post = CommunityVoicePost.objects.create(
            title=draft['title'],
            body=draft['body'],
            context=(str(draft.get('context', '') or '').strip()
                     or str(draft.get('why_it_matters', '') or '')),
            is_summary=is_summary,
            attribution=attribution[:200],
            platform=str(draft.get('platform', '') or '').strip().upper(),
            source_url=str(draft.get('source_url') or item.source_url
                           or _original(item).get('source_url', '') or ''),
            post_date=post_date,
            category=draft.get('category', 'COMMUNITY'),
            video_url=draft.get('video_url', ''),
            lga=resolve_lga(draft.get('lga', '')),
            status='PUBLISHED',
            published_at=timezone.now(),
            reviewed_by=publishing_author())
        try:
            card = render_card(post)
            post.card_image.save(f'voice-post-{post.pk}.png', card, save=True)
        except Exception:
            logger.exception('voice card save failed for post %s', post.pk)
            raise BrainError('image_attach_failed')
        result = {'published': True, 'kind': 'VOICE', 'slug': f'voice-post-{post.pk}',
                  'url_path': '/civic/community-voice/',
                  'image_warning': ''}
        # Owner (1 Dec 2026, §31): all members get an app notification
        # when a Community Voice is posted, as for news/opportunities.
        from core.notifications import notify_all_members
        transaction.on_commit(lambda pid=post.pk, title=post.title: notify_all_members(
            'NEW_VOICE', 'New Community Voice on KPN', title,
            link='/civic/community-voice/', target_type='voice', target_id=pid))
    elif item.kind == 'IMPACT':
        # Human Impact File (29 Nov 2026): mirrors the SIGNAL branch —
        # a Campaign plus a StoryProfile of kind IMPACT carrying the
        # impact framing fields the profile honestly supports. The
        # draft's consent declaration becomes a real ConsentRecord:
        # the profile is flagged as featuring identifiable people, the
        # record is filed under the publishing author, and the standard
        # consent guard then passes on its own evidence. IMPACT never
        # auto-publishes; it reaches here only via the desk handoff.
        author = publishing_author()
        if author is None:
            raise BrainError('no_publishing_author')
        from campaigns.models import Campaign
        from campaigns.source_backfill import name_from_url, source_name_for
        paragraphs = [p.strip() for p in draft['body'].split('\n') if p.strip()]
        source_url, source_name = _draft_source(item, draft)
        source_line = f'Source: {source_url}'.strip()
        blocks = [{'type': 'paragraph', 'data': {'text': str(escape(p))}} for p in paragraphs]
        article = Campaign.objects.create(
            author=author, title=draft['title'],
            slug=unique_slug(Campaign, draft['title']),
            content=str(escape(draft['body'])) + ('\n\n' + str(escape(source_line)) if source_url else ''),
            content_json={'blocks': blocks},
            category=draft.get('category', 'GENERAL'),
            lga=resolve_lga(draft.get('lga', '')),
            status='PUBLISHED', published_at=timezone.now(),
            approved_by=author, verification_status='DEVELOPING',
            reporter_credit='KPN_EDITORIAL',
            source_url=source_url,
            source_name=source_name,
            video_url=draft.get('video_url', ''),
            meta_description=_excerpt(draft['body']))
        article.apply_tag_names(draft.get('tags') or [])
        from story_intelligence.models import ConsentRecord, StoryProfile
        profile, _created = StoryProfile.objects.get_or_create(article=article)
        profile.kind = 'IMPACT'
        profile.why_it_matters = draft.get('why_it_matters', '')
        profile.who_is_affected = draft.get('who_is_affected', '')
        profile.what_is_unknown = draft.get('what_is_unknown', '')
        profile.what_to_watch = draft.get('what_to_watch', '')
        profile.who_contributed = draft.get('who_contributed', '')
        profile.impact_category = draft.get('impact_category', '')
        profile.features_identifiable_people = True
        profile.save()
        basis_raw = str(draft.get('consent_basis', '') or '').strip()
        basis = basis_raw.upper()
        if basis not in dict(ConsentRecord.BASIS_CHOICES):
            if 'GUARDIAN' in basis:
                basis = 'GUARDIAN'
            elif 'VERBAL' in basis:
                basis = 'VERBAL_RECORDED'
            elif 'NOT' in basis and 'REQUIRED' in basis:
                basis = 'NOT_REQUIRED'
            else:
                basis = 'WRITTEN'
        ConsentRecord.objects.create(
            article=article,
            subject_descriptor='Human Impact File published from the editorial desk',
            consent_basis=basis, recorded_by=author,
            notes=f'Consent basis as declared in the brain draft: {basis_raw}'[:2000])
        from story_intelligence.services import (
            ConsentRequiredError, allocate_story_id,
            ensure_consent_for_publish)
        try:
            ensure_consent_for_publish(article)
        except ConsentRequiredError:
            raise BrainError('consent_required')
        try:
            allocate_story_id(article)
            article.save(update_fields=['story_id'])
        except Exception:
            raise BrainError('story_id_allocation_failed')
        item.article = article
        result = {'published': True, 'kind': 'IMPACT', 'slug': article.slug,
                  'url_path': '/impact/stories/',
                  'image_warning': _attach_image(article, draft, source_url=source_url)}
        from core.notifications import notify_all_members
        transaction.on_commit(lambda aid=article.pk, title=article.title: notify_all_members(
            'NEW_ARTICLE', 'New Human Impact File on KPN', title,
            link='/impact/stories/', target_type='article', target_id=aid))
    else:
        from core.models import Opportunity
        try:
            link = canonical(draft.get('application_link', ''))
        except (FetchError, ValueError):
            raise BrainError('invalid_application_link')
        if len(link) > 200:
            raise BrainError('application_link_too_long')
        deadline = None
        if draft.get('deadline', '').strip():
            deadline = date.fromisoformat(draft['deadline'].strip())
        source_url = str(item.source_url or _original(item).get('source_url', '') or '')
        opportunity = Opportunity.objects.create(
            title=draft['title'], slug=unique_slug(Opportunity, draft['title']),
            category=draft['category'], provider=draft['provider'][:200],
            description=draft['body'] + ('\n\nSource: ' + source_url if source_url else ''),
            requirements=draft.get('requirements', ''),
            benefits=draft.get('benefits', ''),
            application_link=link, deadline=deadline, status='OPEN',
            video_url=draft.get('video_url', ''))
        item.opportunity = opportunity
        result = {'published': True, 'kind': 'OPPORTUNITY', 'slug': opportunity.slug,
                  'url_path': '/opportunities/',
                  'image_warning': ''}
        # Owner (27 Nov 2026): all members get an app notification when
        # a new opportunity is posted.
        from core.notifications import notify_all_members
        transaction.on_commit(lambda oid=opportunity.pk, title=opportunity.title, slug=opportunity.slug: notify_all_members(
            'NEW_OPPORTUNITY', 'New opportunity on KPN', title,
            link=f'/opportunities/{slug}/', target_type='opportunity', target_id=oid))

    item.draft = draft
    item.title = draft['title']
    # §31 (owner, 1 Dec 2026): the brain holds standing permission to
    # auto-publish, so a successfully published item counts as
    # REVIEWED — it lands in the terminal APPLIED state, not
    # HANDED_OFF. Only a publish that fails (BrainError raised above,
    # before this point) leaves the item in REVIEW/WAITING for a
    # human. HANDED_OFF remains the state for desk handoffs whose
    # content is not live yet (e.g. a news article left PENDING).
    item.state = 'APPLIED'
    item.version += 1
    item.save()
    Job.objects.filter(item=item, state__in=['QUEUED', 'BLOCKED']).update(state='DONE', error_code='')
    Audit.objects.create(item=item, action='CLAUDE_AUTO_PUBLISHED',
                         detail={'kind': item.kind, 'slug': result['slug'],
                                 'image_warning': result['image_warning']})
    return result


def _excerpt(body, limit=160):
    text = ' '.join((body or '').split())
    return text[:limit]


def maybe_auto_publish(item):
    """Publish a freshly drafted brain item when the owner has enabled
    auto-publish. Returns the publish result dict, or None when disabled.
    A publish failure never loses the draft: the item stays in REVIEW and
    the failure code is returned under 'publish_error'."""
    # VOICE and IMPACT never auto-publish (29 Nov 2026): a voice post
    # is a person's own words and an impact file carries a consent
    # declaration — both wait for an editor at the desk.
    if not auto_publish_enabled() or item.kind not in ('NEWS', 'OPPORTUNITY', 'SIGNAL'):
        return None
    # Signal gate REMOVED (owner decision, 8 Dec 2026): every validated
    # SIGNAL auto-publishes, including SECURITY_RESILIENCE signals and
    # ESTABLISHED-confidence signals. Nothing in the signal lane waits
    # for the desk any more.
    try:
        return publish_brain_item(item)
    except BrainError as exc:
        code = exc.code
        detail = exc.detail
        extra = exc.extra
    except Exception:
        # §49: an unexpected publish failure must never crash the
        # submission or lose the draft. The publish transaction has
        # rolled back; the item stays in REVIEW and the brain gets a
        # stable code it can report and retry from.
        logger.exception('auto-publish crashed for item %s', item.pk)
        code = 'publish_failed'
        detail = ''
        extra = {}
    try:
        Audit.objects.create(item=item, action='CLAUDE_AUTO_PUBLISH_FAILED',
                             detail={'code': code, 'detail': detail})
    except Exception:
        logger.exception('auto-publish failure audit failed for item %s',
                         item.pk)
    result = {'published': False, 'publish_error': code}
    if detail:
        result['publish_error_detail'] = detail
    result.update(extra)
    return result
