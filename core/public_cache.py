"""§63 (13 Dec 2026) — short-TTL cache for anonymous public reads.
§67 (23 Dec 2026) — emergency traffic cut on top of §63.

Neon transfer is the bytes the database sends to its clients. Every
public page and public API list used to re-read full rows from Neon on
every call: there was no data cache and no conditional-GET support
anywhere, so repeat readers, the app, crawlers and any frequent
external caller each paid the full database read again.

This module caches the *rendered* anonymous public response in the
process-local cache (Django LocMem, configured in settings) for a
short TTL and answers conditional requests with an ETag. Repeat calls
inside the TTL touch no database rows at all.

Boundaries, deliberately strict:

- Anonymous GET/HEAD only. A signed-in request is never served from,
  or stored in, this cache, so member data, notifications,
  announcements and role-shaped pages are unaffected. (The one
  exception is the explicitly per-user API variant below, used only
  for the notification badge count and only in emergency mode.)
- Only responses the caller explicitly wraps (public read pages and
  AllowAny API lists/details). Brain endpoints are NOT cached: the
  editorial dedupe check must always see the latest published list.
- Freshness: a newly published story can take up to the TTL to appear
  on a cached public list — except that any save/delete of a
  public-content record clears the whole cache (see invalidation at
  the bottom), so publishing still shows immediately in the process
  that handled the write.

§67 emergency mode (settings.KPN_EMERGENCY_TRAFFIC_CUT, on by default
in this package; set the Render env var to 0/false to switch off
without a code change):

- TTLs stretch: normal public reads 120s -> 1 hour, long reads
  (sitemap/robots, 300s) -> 6 hours. Publishing still clears the
  cache in-process, so new content is not hidden for an hour; what
  stretches is only how long *unchanged* pages are re-served without
  re-reading Neon. Time-based changes with no write (an opportunity
  passing its deadline, a view count) can lag up to the TTL.
- Cache keys ignore tracking query parameters (utm_*, fbclid,
  gclid, ...) and parameter order, and treat www.kpn.com.ng and
  kpn.com.ng as one host. Before this, every Facebook/WhatsApp share
  link carried unique tracking parameters, so every shared-link
  click was a cache miss and a full database read, and the junk
  entries evicted real ones from the 1,000-entry cache.
- HEAD requests are cached like GET (crawlers and link checkers use
  HEAD; before this every HEAD was a full uncached database read).
- The article page is cached for anonymous readers. Its view count
  is kept honest with one tiny UPDATE on a cache hit (returns a row
  count, not the article), instead of re-reading the article, its
  tags, related stories and story panel on every read. The number
  printed on the cached page can lag until the TTL or the next
  publish clears the cache.
- A staff.User save no longer clears the whole cache in emergency
  mode: logins update last_login, so every sign-in was wiping the
  public cache in that process. Leadership/profile edits can
  therefore lag up to the TTL in emergency mode.
"""
import hashlib
from functools import wraps
from urllib.parse import parse_qsl

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseNotModified

DEFAULT_TTL = 120
EMERGENCY_TTL = 3600          # normal public reads in emergency mode
EMERGENCY_LONG_TTL = 21600    # sitemap/robots (ttl >= 300) in emergency
PER_USER_TTL = 60             # notification badge, emergency only

# Query parameters that never change what a public page shows. They
# arrive on shared links (Facebook, WhatsApp, Google, mail) and each
# unique value used to mint a separate cache entry.
_TRACKING_PARAMS = frozenset({
    'fbclid', 'gclid', 'dclid', 'gclsrc', 'msclkid', 'mc_cid',
    'mc_eid', 'igshid', 'ref_src', 'ref_url', '_ga', 'yclid',
    'twclid', 'li_fat_id', 'srsltid', 'wbraid', 'gbraid', 'gad_source',
    'gad_medium', 'gad_campaignid', 'vero_id', 'vero_conv',
    '__s', 'hsctatracking', 'mkt_tok',
})


def emergency_mode():
    return bool(getattr(settings, 'KPN_EMERGENCY_TRAFFIC_CUT', False))


def effective_ttl(ttl):
    """Stretch a TTL in emergency mode; identity otherwise."""
    if not emergency_mode():
        return ttl
    if ttl >= 300:
        return max(ttl, EMERGENCY_LONG_TTL)
    return max(ttl, EMERGENCY_TTL)


def _normalised_query(request):
    pairs = [
        (key, value)
        for key, value in parse_qsl(
            request.META.get('QUERY_STRING', ''), keep_blank_values=True)
        if not key.startswith('utm_') and key not in _TRACKING_PARAMS
    ]
    pairs.sort()
    return '&'.join(f'{key}={value}' for key, value in pairs)


def _cache_key(request, suffix=''):
    host = request.META.get('HTTP_HOST', '').lower()
    if host in ('kpn.com.ng', 'www.kpn.com.ng'):
        host = 'kpn.com.ng'
    raw = f"{host}|{request.path}|{_normalised_query(request)}{suffix}"
    return 'kpn63:' + hashlib.sha256(raw.encode()).hexdigest()


def _etag_for(body_bytes):
    return '"' + hashlib.sha256(body_bytes).hexdigest()[:32] + '"'


def _etag_matches(request, etag):
    header = request.META.get('HTTP_IF_NONE_MATCH', '')
    if not header:
        return False
    candidates = [part.strip() for part in header.split(',')]
    return etag in candidates or f'W/{etag}' in candidates or '*' in candidates


def _is_anonymous(request):
    user = getattr(request, 'user', None)
    return not (user is not None and getattr(user, 'is_authenticated', False))


def _count_article_view(slug):
    """One tiny UPDATE so cached article reads still count as views.

    Returns almost no bytes from Neon (a row count) compared with
    re-reading the article, tags, related stories and story panel.
    Failures are swallowed: a view count must never break a read.
    """
    try:
        from django.db.models import F
        from campaigns.models import Campaign
        Campaign.objects.filter(
            slug=slug, status='PUBLISHED').update(views=F('views') + 1)
    except Exception:
        pass


def public_cache(ttl=DEFAULT_TTL, count_article_views=False):
    """Cache an anonymous public Django view response for ``ttl`` seconds.

    ``count_article_views`` is for the article page: on an anonymous
    cache hit the view counter is bumped with one tiny UPDATE using
    the ``slug`` URL kwarg (the miss path already counted the view
    inside the view itself).
    """
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method not in ('GET', 'HEAD') or not _is_anonymous(request):
                return view(request, *args, **kwargs)
            eff_ttl = effective_ttl(ttl)
            key = _cache_key(request)
            hit = cache.get(key)
            if hit is not None:
                body, content_type, etag = hit
                if _etag_matches(request, etag):
                    return HttpResponseNotModified()
                if count_article_views and request.method == 'GET':
                    _count_article_view(kwargs.get('slug', ''))
                response = HttpResponse(body, content_type=content_type)
                response['ETag'] = etag
                response['Cache-Control'] = f'public, max-age={eff_ttl}'
                response['X-KPN-Cache'] = 'hit'
                return response
            response = view(request, *args, **kwargs)
            if getattr(response, 'status_code', None) != 200:
                return response
            if response.has_header('Set-Cookie'):
                return response
            if hasattr(response, 'render'):
                response.render()
            body = response.content
            content_type = response.get('Content-Type', 'text/html; charset=utf-8')
            etag = _etag_for(body)
            cache.set(key, (body, content_type, etag), eff_ttl)
            if _etag_matches(request, etag):
                # §67: revalidating client (browser/app) already has
                # this exact body; answer 304 instead of resending it.
                not_modified = HttpResponseNotModified()
                not_modified['ETag'] = etag
                not_modified['Cache-Control'] = f'public, max-age={eff_ttl}'
                not_modified['X-KPN-Cache'] = 'miss'
                return not_modified
            response['ETag'] = etag
            response['Cache-Control'] = f'public, max-age={eff_ttl}'
            response['X-KPN-Cache'] = 'miss'
            return response
        return wrapped
    return decorator


class PublicAPICacheMixin:
    """DRF mixin: cache AllowAny public GET responses for a short TTL.

    Place first in the class bases. The serialized data (pagination
    envelope included) is cached exactly as produced, so the API
    contract is unchanged; a cache hit simply skips the database.

    Only apply this to endpoints whose response is identical for
    every caller (verified for each §63 endpoint: no serializer or
    view in the set varies by signed-in user, and none exposes
    contact/personal fields). That is what lets signed-in app calls
    share the cache safely. APIView subclasses that implement their
    own handler name it ``get_uncached``; generic views keep their
    ``get`` calling ``super().get()``.

    §67 variants:
    - ``public_cache_anonymous_only``: signed-in callers bypass the
      cache entirely (search, whose results gain a members group
      when signed in). Anonymous results are cached as usual.
    - ``public_cache_per_user``: emergency-only per-user caching for
      the notification badge count. The key carries the user id and
      the response is marked private. Outside emergency mode this
      variant never caches, preserving the old behaviour exactly.
    """
    public_cache_ttl = DEFAULT_TTL
    public_cache_anonymous_only = False
    public_cache_per_user = False

    def _handler(self, request, *args, **kwargs):
        handler = getattr(self, 'get_uncached', None)
        if handler is not None:
            return handler(request, *args, **kwargs)
        return super().get(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        user = getattr(request, 'user', None)
        signed_in = bool(
            user is not None and getattr(user, 'is_authenticated', False))
        if self.public_cache_per_user:
            if not emergency_mode() or not signed_in:
                return self._handler(request, *args, **kwargs)
            ttl = PER_USER_TTL
            key = _cache_key(request, suffix=f'|u{user.pk}')
            cache_control = f'private, max-age={ttl}'
        elif self.public_cache_anonymous_only and signed_in:
            return self._handler(request, *args, **kwargs)
        else:
            ttl = effective_ttl(self.public_cache_ttl)
            key = _cache_key(request)
            cache_control = f'public, max-age={ttl}'
        hit = cache.get(key)
        if hit is not None:
            data, etag = hit
            from rest_framework.response import Response
            if _etag_matches(request, etag):
                return Response(status=304)
            response = Response(data)
            response['ETag'] = etag
            response['Cache-Control'] = cache_control
            response['X-KPN-Cache'] = 'hit'
            return response
        response = self._handler(request, *args, **kwargs)
        if getattr(response, 'status_code', None) == 200 and response.data is not None:
            import json
            body = json.dumps(response.data, sort_keys=True, default=str).encode()
            etag = _etag_for(body)
            cache.set(key, (response.data, etag), ttl)
            if _etag_matches(request, etag):
                from rest_framework.response import Response
                not_modified = Response(status=304)
                not_modified['ETag'] = etag
                not_modified['Cache-Control'] = cache_control
                not_modified['X-KPN-Cache'] = 'miss'
                return not_modified
            response['ETag'] = etag
            response['Cache-Control'] = cache_control
            response['X-KPN-Cache'] = 'miss'
        return response


# §63 invalidation: any save/delete of a public-content record clears
# the whole (small, process-local) public cache, so a newly published
# story/opportunity/voice appears on cached lists immediately rather
# than after the TTL. Writes are rare next to reads; clearing is
# cheap. View-count increments use queryset update() and deliberately
# do not fire these signals.
_INVALIDATING_MODELS = (
    'campaigns.Campaign', 'campaigns.Tag',
    'core.Opportunity', 'core.CommunityInitiative',
    'core.AdvocacyCampaign', 'core.Patron', 'core.CommunityVoicePost',
    'core.CommunityReport', 'core.MediaItem', 'core.FAQ',
    'core.ImpactStory',
    'leadership.Zone', 'leadership.LGA', 'leadership.Ward',
    'leadership.RoleDefinition',
    'staff.User',
    'story_intelligence.Promise', 'story_intelligence.Project',
    'intelligence.Project',
)


def _clear_public_cache(sender, **kwargs):
    # §67: in emergency mode a user save (every login updates
    # last_login) must not wipe the public cache. Leadership and
    # profile changes then lag up to the TTL; publishing still
    # clears instantly via the content models above.
    if emergency_mode() and sender._meta.label_lower == 'staff.user':
        return
    cache.clear()


def register_invalidation():
    from django.apps import apps
    from django.db.models.signals import post_delete, post_save
    for label in _INVALIDATING_MODELS:
        try:
            model = apps.get_model(label)
        except LookupError:
            continue
        post_save.connect(_clear_public_cache, sender=model,
                          dispatch_uid=f'kpn63-save-{label}')
        post_delete.connect(_clear_public_cache, sender=model,
                            dispatch_uid=f'kpn63-del-{label}')
