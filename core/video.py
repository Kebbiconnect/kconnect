"""Embedded video (§57, owner 13 Dec 2026): YouTube, TikTok and
Facebook only. Instagram is excluded on purpose (too heavy); any
other site is rejected too.

Design (one reusable system):
- The ONLY stored value is ``video_url`` on the content record,
  canonicalised at validation time (tracking parameters and share
  spellings removed). Provider, video id, orientation, embed URL
  and thumbnail URL are DERIVED from it by :func:`parse_video_url`
  on every read, so they can never drift out of sync with the link
  an editor pasted, and no extra columns need backfilling.
- Raw embed HTML is never accepted or stored. Embed URLs are built
  here, server-side, from the validated provider + id only.
- Rendering is a click-to-play facade (templates/includes/
  _video_card.html + static/staff/js/kpn-video.js): the initial
  HTML carries no third-party iframe, script, cookie or image.
  The official player loads inside the card only when a visitor
  taps it. Nothing autoplays, ever.

Common spellings a person or the drafting brain actually pastes
are accepted (§55 false-rejection lessons): scheme-less links,
http://, www./m./music. hosts, youtu.be, /shorts/, /live/,
Facebook /watch?v=, /reel/, /share/v/, fb.watch, TikTok
/@user/video/, and the platforms' own embed URLs. Short TikTok
links (vm./vt.tiktok.com, /t/...) cannot be turned into a player
without following them over the network, so they are rejected
with a message that says what to copy instead.
"""
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote, urlsplit

from django.core.exceptions import ValidationError
from django.db import models

PROVIDERS = ('youtube', 'tiktok', 'facebook')
PROVIDER_LABELS = {'youtube': 'YouTube', 'tiktok': 'TikTok',
                   'facebook': 'Facebook'}

INSTAGRAM_MESSAGE = ('Instagram videos cannot be added here. '
                     'Use a YouTube, TikTok or Facebook video link.')
UNSUPPORTED_MESSAGE = ('This video link is not supported. '
                       'Use a YouTube, TikTok or Facebook video link.')
INVALID_MESSAGE = ('This does not look like a full video link. '
                   'Open the video and copy its full link.')
TIKTOK_SHORT_MESSAGE = ('Open this TikTok link first, then copy the '
                        'full link from the video page.')
# §64 (13 Dec 2026): a Facebook share link (share/v, share/r,
# fb.watch) carries only a share code. The official player
# (plugins/video.php?href=...) cannot resolve a share code and shows
# "Video unavailable" even for a public video — proven live on the
# Dambe story, whose share link resolves to a public reel. Share
# links are therefore refused at save time with instructions, like
# TikTok short links. A share link already stored renders as a plain
# link card instead of a broken player (see VideoEmbedMixin.video).
FACEBOOK_SHARE_MESSAGE = ('This is a Facebook share link, and share '
                          'links cannot play here. Open the video on '
                          'Facebook, then copy the full link from the '
                          'video page (it contains /reel/ or /watch).')

_YOUTUBE_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
_TIKTOK_ID = re.compile(r'^\d{10,25}$')
_TIKTOK_USER = re.compile(r'^[A-Za-z0-9._]{1,30}$')
_FACEBOOK_ID = re.compile(r'^\d{5,25}$')
_FACEBOOK_CODE = re.compile(r'^[A-Za-z0-9_-]{6,60}$')

_YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com',
                  'music.youtube.com', 'youtube-nocookie.com',
                  'www.youtube-nocookie.com'}
_YOUTUBE_SHORT_HOSTS = {'youtu.be', 'www.youtu.be'}
_TIKTOK_HOSTS = {'tiktok.com', 'www.tiktok.com', 'm.tiktok.com'}
_TIKTOK_SHORT_HOSTS = {'vm.tiktok.com', 'vt.tiktok.com'}
_FACEBOOK_HOSTS = {'facebook.com', 'www.facebook.com',
                   'm.facebook.com', 'web.facebook.com'}
_FACEBOOK_SHORT_HOSTS = {'fb.watch', 'www.fb.watch'}
_INSTAGRAM_HOSTS = {'instagram.com', 'www.instagram.com',
                    'm.instagram.com', 'instagr.am', 'www.instagr.am'}


class VideoError(ValueError):
    """A rejected video link, with a stable machine code for the
    brain API and a plain-English message for people."""

    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class VideoRef:
    provider: str            # 'youtube' | 'tiktok' | 'facebook'
    video_id: str            # validated id (FB share code for share links)
    canonical_url: str       # the stored, cleaned public link
    embed_url: str           # official player, built from the id only
    thumbnail_url: str       # '' when the platform needs an API call
    orientation: str         # 'landscape' (16:9) | 'portrait' (9:16)

    @property
    def label(self):
        return PROVIDER_LABELS[self.provider]

    def as_dict(self):
        return {
            'video_url': self.canonical_url,
            'video_provider': self.provider,
            'video_id': self.video_id,
            'video_embed_url': self.embed_url,
            'video_thumbnail_url': self.thumbnail_url,
            'video_orientation': self.orientation,
        }


def _youtube(video_id, orientation='landscape'):
    return VideoRef(
        provider='youtube', video_id=video_id,
        # A Short keeps its /shorts/ spelling as the canonical link
        # so the portrait shape survives re-parsing the stored URL.
        canonical_url=(f'https://www.youtube.com/shorts/{video_id}'
                       if orientation == 'portrait' else
                       f'https://www.youtube.com/watch?v={video_id}'),
        embed_url=(f'https://www.youtube-nocookie.com/embed/{video_id}'
                   '?rel=0'),
        thumbnail_url=f'https://i.ytimg.com/vi/{video_id}/hqdefault.jpg',
        orientation=orientation)


def _tiktok(video_id, username=''):
    canonical = (f'https://www.tiktok.com/@{username}/video/{video_id}'
                 if username else
                 f'https://www.tiktok.com/video/{video_id}')
    return VideoRef(
        provider='tiktok', video_id=video_id, canonical_url=canonical,
        embed_url=f'https://www.tiktok.com/embed/v2/{video_id}',
        thumbnail_url='', orientation='portrait')


def _facebook(video_id, canonical_url, orientation='landscape',
              embeddable=True):
    href = quote(canonical_url, safe='')
    return VideoRef(
        provider='facebook', video_id=video_id,
        canonical_url=canonical_url,
        # embed_url is '' for a legacy stored share link: the card
        # then renders as a link to Facebook, never a broken player.
        embed_url=(('https://www.facebook.com/plugins/video.php'
                    f'?href={href}&show_text=false') if embeddable else ''),
        thumbnail_url='', orientation=orientation)


def _segments(path):
    return [unquote(part) for part in path.split('/') if part]


def _parse_youtube(host, path, query):
    parts = _segments(path)
    video_id = ''
    orientation = 'landscape'
    if host in _YOUTUBE_SHORT_HOSTS:
        video_id = parts[0] if parts else ''
    elif parts and parts[0] == 'watch':
        video_id = (parse_qs(query).get('v') or [''])[0]
    elif len(parts) >= 2 and parts[0] in ('shorts', 'live', 'embed', 'v'):
        video_id = parts[1]
        orientation = 'portrait' if parts[0] == 'shorts' else 'landscape'
    if not _YOUTUBE_ID.match(video_id or ''):
        raise VideoError('invalid_video_url', INVALID_MESSAGE)
    return _youtube(video_id, orientation)


def _parse_tiktok(host, path):
    parts = _segments(path)
    if host in _TIKTOK_SHORT_HOSTS or (parts and parts[0] == 't'):
        raise VideoError('invalid_video_url', TIKTOK_SHORT_MESSAGE)
    username = ''
    video_id = ''
    if len(parts) >= 3 and parts[0].startswith('@') and parts[1] == 'video':
        username = parts[0][1:]
        video_id = parts[2]
        if not _TIKTOK_USER.match(username):
            raise VideoError('invalid_video_url', INVALID_MESSAGE)
    elif len(parts) >= 2 and parts[0] == 'video':
        video_id = parts[1]
    elif len(parts) >= 3 and parts[0] in ('embed', 'player'):
        # The platform's own embed spellings: /embed/v2/<id>,
        # /player/v1/<id>.
        video_id = parts[2]
    if not _TIKTOK_ID.match(video_id or ''):
        raise VideoError('invalid_video_url', INVALID_MESSAGE)
    return _tiktok(video_id, username)


def _parse_facebook(host, path, query, legacy_share=False):
    parts = _segments(path)
    if host in _FACEBOOK_SHORT_HOSTS:
        code = parts[0] if parts else ''
        if not _FACEBOOK_CODE.match(code):
            raise VideoError('invalid_video_url', INVALID_MESSAGE)
        if not legacy_share:
            raise VideoError('facebook_share_link', FACEBOOK_SHARE_MESSAGE)
        return _facebook(code, f'https://fb.watch/{code}',
                         embeddable=False)
    params = parse_qs(query)
    if parts and parts[0] == 'watch':
        video_id = (params.get('v') or [''])[0]
        if _FACEBOOK_ID.match(video_id or ''):
            return _facebook(
                video_id,
                f'https://www.facebook.com/watch/?v={video_id}')
    elif parts and parts[0] == 'video.php':
        video_id = (params.get('v') or [''])[0]
        if _FACEBOOK_ID.match(video_id or ''):
            return _facebook(
                video_id,
                f'https://www.facebook.com/watch/?v={video_id}')
    elif len(parts) >= 2 and parts[0] == 'reel':
        video_id = parts[1]
        if _FACEBOOK_ID.match(video_id):
            return _facebook(
                video_id, f'https://www.facebook.com/reel/{video_id}',
                orientation='portrait')
    elif len(parts) >= 3 and parts[0] == 'share' and parts[1] in ('v', 'r'):
        code = parts[2]
        if _FACEBOOK_CODE.match(code):
            if not legacy_share:
                raise VideoError('facebook_share_link',
                                 FACEBOOK_SHARE_MESSAGE)
            return _facebook(
                code,
                f'https://www.facebook.com/share/{parts[1]}/{code}/',
                orientation='portrait' if parts[1] == 'r' else 'landscape',
                embeddable=False)
    elif 'videos' in parts:
        # /<page>/videos/<id>/ and the older /<page>/videos/<slug>/<id>/
        tail = parts[parts.index('videos') + 1:]
        video_id = tail[-1] if tail else ''
        if _FACEBOOK_ID.match(video_id):
            return _facebook(
                video_id,
                f'https://www.facebook.com/watch/?v={video_id}')
    elif len(parts) >= 2 and parts[0] == 'plugins' \
            and parts[1] == 'video.php':
        # The platform's own embed URL pasted back in: follow its
        # href parameter through the same validation, once.
        inner = (params.get('href') or [''])[0]
        if inner:
            return parse_video_url(inner)
    raise VideoError('invalid_video_url', INVALID_MESSAGE)


def parse_video_url(raw, legacy_share=False):
    """Validate a pasted video link.

    Returns None for a blank value (no video), a VideoRef for a
    supported public YouTube/TikTok/Facebook video, and raises
    VideoError (stable ``code`` + plain message) for everything
    else — Instagram included, by the owner's decision.
    """
    value = str(raw or '').strip()
    if not value:
        return None
    if len(value) > 1000 or '<' in value or '>' in value \
            or any(ch.isspace() for ch in value):
        raise VideoError('invalid_video_url', INVALID_MESSAGE)
    if '://' not in value:
        value = 'https://' + value
    try:
        split = urlsplit(value)
        port = split.port
    except ValueError:
        raise VideoError('invalid_video_url', INVALID_MESSAGE)
    if split.scheme.lower() not in ('http', 'https') \
            or split.username or split.password or port:
        raise VideoError('invalid_video_url', INVALID_MESSAGE)
    host = (split.hostname or '').lower()
    if host in _INSTAGRAM_HOSTS:
        raise VideoError('instagram_video_not_supported',
                         INSTAGRAM_MESSAGE)
    if host in _YOUTUBE_HOSTS or host in _YOUTUBE_SHORT_HOSTS:
        return _parse_youtube(host, split.path, split.query)
    if host in _TIKTOK_HOSTS or host in _TIKTOK_SHORT_HOSTS:
        return _parse_tiktok(host, split.path)
    if host in _FACEBOOK_HOSTS or host in _FACEBOOK_SHORT_HOSTS:
        return _parse_facebook(host, split.path, split.query,
                               legacy_share=legacy_share)
    raise VideoError('unsupported_video_provider', UNSUPPORTED_MESSAGE)


def clean_video_url(raw):
    """Canonical stored form of a video link ('' when blank).

    Raises django ValidationError with the plain message, for use
    in forms, model clean() and serializer validation."""
    try:
        ref = parse_video_url(raw)
    except VideoError as exc:
        raise ValidationError(exc.message, code=exc.code)
    return ref.canonical_url if ref else ''


class VideoEmbedMixin(models.Model):
    """Adds the one reusable ``video_url`` field (§57) to a content
    model. Provider/id/embed/thumbnail/orientation are derived
    properties — see the module docstring for why nothing else is
    stored."""

    video_url = models.URLField(
        max_length=500, blank=True, verbose_name='Video link',
        help_text='YouTube, TikTok or Facebook video link. '
                  'Instagram links do not work here.')

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        if self.video_url:
            try:
                self.video_url = clean_video_url(self.video_url)
            except ValidationError as exc:
                raise ValidationError({'video_url': exc.messages})

    @property
    def video(self):
        """The validated VideoRef, or None. Never raises: a stored
        value that no longer parses (hand-edited row, future rule
        change) simply renders no card instead of breaking a page."""
        if not self.video_url:
            return None
        cached = self.__dict__.get('_video_ref_cache', False)
        if cached is not False and cached[0] == self.video_url:
            return cached[1]
        try:
            # legacy_share: a share link stored before §64 still
            # renders, as a link card with no embed URL.
            ref = parse_video_url(self.video_url, legacy_share=True)
        except VideoError:
            ref = None
        self.__dict__['_video_ref_cache'] = (self.video_url, ref)
        return ref

    @property
    def video_provider(self):
        ref = self.video
        return ref.provider if ref else ''

    @property
    def video_id(self):
        ref = self.video
        return ref.video_id if ref else ''

    @property
    def video_embed_url(self):
        ref = self.video
        return ref.embed_url if ref else ''

    @property
    def video_thumbnail_url(self):
        ref = self.video
        return ref.thumbnail_url if ref else ''

    @property
    def video_orientation(self):
        ref = self.video
        return ref.orientation if ref else ''
