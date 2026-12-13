"""KPN coverage by LGA (Page-by-Page Upgrade, Priority 5; §59).

Two variants share this builder:

- Internal (default): powers the President dashboard. Includes
  ``members`` / ``wards_active`` from the member register.
- Public (``public=True``): powers the public Kebbi State map on
  /impact/ and the public impact API. §60 (owner correction,
  13 Dec 2026): each LGA card shows its verified-member count,
  but the platform-wide total of active members is never stated
  publicly (page, API or meta). Ward-presence figures remain
  internal (``None`` publicly). Public rows also count only
  records that are already public:

  - ``stories``      — published stories placed in the LGA by an
                       explicit ``intelligence.ArticleLocation``
                       record (never guessed from a story's words);
  - ``initiatives``  — community initiatives recorded in the LGA
                       (shown on the public Community Hub);
  - ``promises``     — commitments tracked in the LGA (Promise
                       Tracker, public);
  - ``projects``     — projects tracked in the LGA (Project
                       Tracker, public);
  - ``opportunities``— open opportunities placed in the LGA
                       (Opportunities Hub, public statuses only).

Coverage strength is the number of the variant's five record types
present in the LGA (0–5) and drives the choropleth: an LGA with no
records is shaded as not yet covered and counted as such — nothing
is shaded or counted that does not exist. Boundary geometry is the
validated HDX COD-AB dataset already used by the intelligence
tracking map (``intelligence.map_data``); LGAs without verified
geometry simply do not draw, and still appear in the list.
"""
from django.db.models import Count

from leadership.models import LGA
from staff.models import User

from .models import CommunityInitiative, Opportunity

# Choropleth fills — shades of the KPN brand green, bucketed by how
# many of the five coverage record types are present in the LGA.
_FILL_STOPS = (
    (0, '#e9f0ea'),
    (1, '#c8e6cf'),
    (2, '#93d3a4'),
    (3, '#57bd78'),
    (4, '#28a745'),
    (5, '#176b36'),
)


def fill_for(strength):
    fill = _FILL_STOPS[0][1]
    for minimum, colour in _FILL_STOPS:
        if strength >= minimum:
            fill = colour
    return fill


def _count_by_lga(queryset, lga_field='lga_id'):
    return {
        row[lga_field]: row['n']
        for row in queryset.values(lga_field).annotate(n=Count('id'))
    }


def coverage_rows(public=False):
    """One coverage row per LGA in the leadership directory.

    ``public=True`` (§59) counts only already-public records and
    leaves member-register figures as ``None``; the internal
    variant (President dashboard) is unchanged.
    """
    from intelligence.models import ArticleLocation, Project
    from story_intelligence.models import Promise

    # §60: per-LGA verified-member counts are public on the LGA
    # cards; only the platform-wide total is withheld (see
    # coverage_totals). Ward-presence stays internal.
    members = _count_by_lga(
        User.objects.filter(status='VERIFIED', lga__isnull=False))
    if public:
        wards_active = {}
    else:
        wards_active = {
            row['lga_id']: row['n']
            for row in User.objects.filter(
                status='VERIFIED', ward__isnull=False)
            .values('lga_id').annotate(n=Count('ward_id', distinct=True))
        }
    stories = {
        row['lga_id']: row['n']
        for row in ArticleLocation.objects.filter(
            article__status='PUBLISHED')
        .values('lga_id').annotate(n=Count('article_id', distinct=True))
    }
    initiatives = _count_by_lga(
        CommunityInitiative.objects.filter(lga__isnull=False))
    # §59: public counts respect the trackers' own public gate
    # (public_display=APPROVED, §41) — a promise/project still
    # pending review or restricted is not public and must not be
    # counted on a public page. Internal rows count every record.
    promise_qs = Promise.objects.filter(lga__isnull=False)
    project_qs = Project.objects.filter(lga__isnull=False)
    if public:
        promise_qs = promise_qs.filter(public_display='APPROVED')
        project_qs = project_qs.filter(public_display='APPROVED')
    promises = _count_by_lga(promise_qs)
    projects = _count_by_lga(project_qs)
    opportunities = _count_by_lga(Opportunity.objects.filter(
        lga__isnull=False,
        status__in=['OPEN', 'CLOSING_SOON', 'VERIFICATION_PENDING']))

    from intelligence.article_locations import lga_slug
    from intelligence.map_data import LGA_GEOMETRY

    rows = []
    lgas = (
        LGA.objects.select_related('zone')
        .annotate(wards_total=Count('wards', distinct=True))
        .order_by('name')
    )
    for lga in lgas:
        row = {
            'lga': lga,
            'members': members.get(lga.pk, 0),
            'wards_active': (
                None if public else wards_active.get(lga.pk, 0)),
            'wards_total': lga.wards_total,
            'stories': stories.get(lga.pk, 0),
            'initiatives': initiatives.get(lga.pk, 0),
            'promises': promises.get(lga.pk, 0),
            'projects': projects.get(lga.pk, 0),
            'opportunities': opportunities.get(lga.pk, 0),
        }
        strength_keys = (
            ('stories', 'initiatives', 'promises', 'projects',
             'opportunities') if public else
            ('members', 'stories', 'initiatives', 'promises',
             'projects'))
        row['strength'] = sum(
            1 for key in strength_keys if row[key] > 0)
        row['covered'] = row['strength'] > 0
        row['geometry'] = LGA_GEOMETRY.get(lga.name)
        row['fill'] = fill_for(row['strength'])
        row['news_slug'] = lga_slug(lga)
        rows.append(row)
    return rows


def coverage_totals(rows, include_members_total=True):
    """Statewide summary over the coverage rows.

    §60: public callers pass ``include_members_total=False`` — the
    per-LGA member counts are public, but no public page/API/meta
    states the platform-wide total of active members. The internal
    President variant keeps the total.
    """
    return {
        'lgas_total': len(rows),
        'lgas_covered': sum(1 for row in rows if row['covered']),
        'members': (
            sum(row['members'] or 0 for row in rows)
            if include_members_total else None),
        'stories': sum(row['stories'] for row in rows),
        'initiatives': sum(row['initiatives'] for row in rows),
        'promises': sum(row['promises'] for row in rows),
        'projects': sum(row['projects'] for row in rows),
        'opportunities': sum(row['opportunities'] for row in rows),
    }
