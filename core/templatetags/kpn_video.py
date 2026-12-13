"""Embedded-video facade tag (§57).

Usage: {% load kpn_video %}{% video_card article %}
       {% video_card post title=post.title poster=post.card_image %}

Renders nothing when the record has no valid video link. The
initial HTML is a same-origin facade only — no third-party
iframe, script, cookie or image; kpn-video.js loads the official
player inside the card when a visitor taps it. The poster is the
record's own local image when it has one (never a third-party
thumbnail, so nothing loads from YouTube/TikTok/Facebook before
the tap)."""
from django import template

register = template.Library()


def _poster_url(obj, poster):
    candidate = poster
    if candidate is None:
        for attr in ('featured_image', 'image', 'card_image'):
            candidate = getattr(obj, attr, None)
            if candidate:
                break
    if not candidate:
        return ''
    if isinstance(candidate, str):
        return candidate
    try:
        return candidate.url
    except (ValueError, AttributeError):
        return ''


@register.inclusion_tag('includes/_video_card.html')
def video_card(obj, title='', poster=None, source_label=''):
    ref = getattr(obj, 'video', None)
    if ref is None:
        return {'video': None}
    return {
        'video': ref,
        'video_title': title or getattr(obj, 'title', '') or 'Video',
        'video_poster': _poster_url(obj, poster),
        'video_source_label': source_label,
    }
