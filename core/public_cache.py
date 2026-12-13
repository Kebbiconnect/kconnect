"""§63 (13 Dec 2026) — short-TTL cache for anonymous public reads.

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

- Anonymous GET only. A signed-in request is never served from, or
  stored in, this cache, so member data, notifications, announcements
  and role-shaped pages are unaffected.
- Only responses the caller explicitly wraps (public read pages and
  AllowAny API lists/details). Brain endpoints are NOT cached: the
  editorial dedupe check must always see the latest published list.
- The web article page is NOT cached: it increments the view count.
- Freshness: a newly published story can take up to the TTL
  (default 120 seconds) to appear on a cached public list. That is
  the accepted trade for keeping the free database inside its
  transfer cap; detail pages for opportunities/community/advocacy
  use the same TTL.
"""
import hashlib
from functools import wraps

from django.core.cache import cache
from django.http import HttpResponse, HttpResponseNotModified

DEFAULT_TTL = 120


def _cache_key(request):
    query = request.META.get('QUERY_STRING', '')
    host = request.META.get('HTTP_HOST', '')
    raw = f"{host}|{request.path}|{query}"
    return 'kpn63:' + hashlib.sha256(raw.encode()).hexdigest()


def _etag_for(body_bytes):
    return '"' + hashlib.sha256(body_bytes).hexdigest()[:32] + '"'


def _is_anonymous(request):
    user = getattr(request, 'user', None)
    return not (user is not None and getattr(user, 'is_authenticated', False))


def public_cache(ttl=DEFAULT_TTL):
    """Cache an anonymous public Django view response for ``ttl`` seconds."""
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method != 'GET' or not _is_anonymous(request):
                return view(request, *args, **kwargs)
            key = _cache_key(request)
            hit = cache.get(key)
            if hit is not None:
                body, content_type, etag = hit
                if request.META.get('HTTP_IF_NONE_MATCH') == etag:
                    return HttpResponseNotModified()
                response = HttpResponse(body, content_type=content_type)
                response['ETag'] = etag
                response['Cache-Control'] = f'public, max-age={ttl}'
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
            cache.set(key, (body, content_type, etag), ttl)
            response['ETag'] = etag
            response['Cache-Control'] = f'public, max-age={ttl}'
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
    """
    public_cache_ttl = DEFAULT_TTL

    def get(self, request, *args, **kwargs):
        key = _cache_key(request)
        hit = cache.get(key)
        if hit is not None:
            data, etag = hit
            from rest_framework.response import Response
            if request.META.get('HTTP_IF_NONE_MATCH') == etag:
                return Response(status=304)
            response = Response(data)
            response['ETag'] = etag
            response['Cache-Control'] = f'public, max-age={self.public_cache_ttl}'
            response['X-KPN-Cache'] = 'hit'
            return response
        handler = getattr(self, 'get_uncached', None)
        if handler is not None:
            response = handler(request, *args, **kwargs)
        else:
            response = super().get(request, *args, **kwargs)
        if getattr(response, 'status_code', None) == 200 and response.data is not None:
            import json
            body = json.dumps(response.data, sort_keys=True, default=str).encode()
            etag = _etag_for(body)
            cache.set(key, (response.data, etag), self.public_cache_ttl)
            response['ETag'] = etag
            response['Cache-Control'] = f'public, max-age={self.public_cache_ttl}'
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
