"""Site-wide grouped search (KPN §50, owner-approved).

GET /api/v1/search/?q=<text>&limit=<n>

Read-only, public (AllowAny) search over PUBLIC content only, returning
grouped results for the website search UI:

    {
      "query": "jega",
      "limit": 5,
      "groups": {
        "newsroom":      [{"title": ..., "url": ..., "subtitle": ..., "meta": {...}}],
        "opportunities": [...],
        "community":     [...],
        "pages":         [...],
        "members":       [...]
      },
      "totals": {"newsroom": 12, "opportunities": 3, ...}
    }

Rules pinned here:

- Published Campaigns only (status='PUBLISHED'); title, subheadline,
  location and body content are searched, so a story that merely
  mentions a member's name still surfaces.
- Opportunities in the same public states as the public list
  (OPEN / CLOSING_SOON / VERIFICATION_PENDING); CLOSED never appears.
- Community: CommunityInitiative records (all lifecycle states are
  public on the Community Hub) plus PUBLISHED CommunityVoicePost
  records. Draft/in-review/archived voice posts never appear.
- Pages: a static registry seeded from the public sitemap pages in
  core.views.sitemap_xml, matched on title + keywords.
- Members (owner-approved, incl. member names; SIGNED-IN members
  only — anonymous requests receive no members group at all):
  VERIFIED, active,
  non-superuser staff.User records matched on first/last/full name.
  The privacy floor is absolute — a member result carries ONLY the
  name, role/title and a small address line (ward/area — LGA),
  plus a URL only where a public
  profile exists (office holders: verified users holding a role
  definition, mirroring core.views.view_profile / Decision 4).
  Ordinary members get url=None. Phone, email and every other
  contact field are never selected into the payload, for any group.

Queries shorter than 2 characters return empty groups with HTTP 200.
``limit`` is per group, default 5, capped at 10.
"""
from django.db.models import CharField, Q, Value
from django.db.models.functions import Concat
from django.urls import NoReverseMatch, reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import permissions
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from campaigns.models import Campaign
from core.models import CommunityInitiative, CommunityVoicePost, Opportunity
from leadership.access import role_title
from staff.models import User
from core.public_cache import PublicAPICacheMixin  # §67 anonymous search cache

MIN_QUERY_LENGTH = 2
MAX_QUERY_LENGTH = 100
DEFAULT_LIMIT = 5
MAX_LIMIT = 10

GROUP_NAMES = ('newsroom', 'opportunities', 'community', 'pages', 'members')

# Public opportunity states — identical to OpportunityListView and the
# website hub (VERIFICATION_PENDING is public with a "Verifying" badge;
# CLOSED is archive-only and excluded from search).
PUBLIC_OPPORTUNITY_STATUSES = ('OPEN', 'CLOSING_SOON', 'VERIFICATION_PENDING')


class SearchThrottle(SimpleRateThrottle):
    """Per-IP throttle for the public search endpoint.

    Follows the OpportunityReportThrottle pattern (rate in code, no
    settings change). Search is read-only and cheap, but it can
    enumerate member names, so it is not left unthrottled.
    """

    scope = 'site_search'

    def get_rate(self):
        return '60/min'

    def get_cache_key(self, request, view):
        return self.cache_format % {
            'scope': self.scope, 'ident': self.get_ident(request)}


# Static public pages registry. Seeded from the sitemap's public page
# list (core.views.sitemap_xml) plus the other public information
# pages in core.urls. URLs are resolved with reverse() at request
# time; a page whose route disappears is skipped, never guessed.
# Each entry: (url name, title, subtitle, keywords)
PAGE_REGISTRY = (
    ('core:home', 'Home', 'Kebbi Progressive Youth Network',
     'home kpn kebbi progressive youth network one voice one change'),
    ('core:about', 'About KPN', 'Who we are and what we do',
     'about who we are mission vision history trustees'),
    ('campaigns:newsroom', 'Newsroom', 'Latest verified news from Kebbi State',
     'news newsroom stories articles headlines updates'),
    ('core:opportunities', 'Opportunities', 'Scholarships, grants, jobs and training',
     'opportunities scholarship grant job internship fellowship training '
     'empowerment apply application deadline'),
    ('core:opportunities_archive', 'Opportunities Archive',
     'Past opportunities', 'opportunities archive closed past expired'),
    ('core:community', 'Community', 'Community initiatives across Kebbi State',
     'community initiatives projects welfare volunteer humanitarian'),
    ('core:community_voice', 'Community Voice',
     'Voices and concerns from our communities',
     'community voice quotes residents concerns speak'),
    ('core:advocacy', 'Advocacy', 'Advocacy campaigns',
     'advocacy campaigns civic action'),
    ('core:civic', 'Civic Engagement', 'Civic education and governance',
     'civic engagement education governance citizenship voting pvc'),
    ('core:civic_education', 'Civic Education', 'Know your rights and duties',
     'civic education rights duties constitution voting pvc registration'),
    ('core:civic_governance', 'Governance', 'How government works',
     'governance government accountability transparency budget'),
    ('core:election_observation', 'Election Observation',
     'KPN election observation', 'election observation observer voting results'),
    ('core:leadership', 'Leadership', 'KPN office holders and leadership directory',
     'leadership leaders executives office holders directory president '
     'director zonal lga ward'),
    ('core:patrons', 'Patrons', 'Our patrons', 'patrons grand patron supporters'),
    ('core:impact', 'Impact', 'Our impact in numbers',
     'impact metrics numbers results coverage'),
    ('core:gallery', 'Gallery', 'Photos from KPN activities',
     'gallery photos pictures images'),
    ('core:faq', 'Frequently Asked Questions', 'Answers to common questions',
     'faq questions help answers join membership'),
    ('core:contact', 'Contact Us', 'Get in touch with KPN',
     'contact us reach message address office'),
    ('core:support_us', 'Support Us', 'Support the work of KPN',
     'support donate donation contribute partner'),
    ('core:report_a_story', 'Report a Story', 'Send us a story tip',
     'report story tip news send submit'),
    ('core:download_app', 'Download the KPN App', 'Get the Android app',
     'download app android mobile apk install'),
    ('core:code_of_conduct', 'Code of Conduct', 'Rules for KPN members',
     'code of conduct rules behaviour members discipline'),
    ('core:methodology', 'Methodology', 'How we verify and publish',
     'methodology verification how we work editorial standards'),
    ('core:corrections', 'Corrections', 'Corrections and clarifications',
     'corrections clarification errors retraction'),
    ('core:privacy_policy', 'Privacy Policy', 'How we handle your information',
     'privacy policy data protection personal information'),
    ('core:network_rankings', 'Network Rankings', 'Highest engagers',
     'rankings highest engagers leaderboard points'),
)


def _empty_payload(query, limit, include_members=False):
    names = GROUP_NAMES if include_members else GROUP_NAMES[:-1]
    return {
        'query': query,
        'limit': limit,
        'groups': {name: [] for name in names},
        'totals': {name: 0 for name in names},
    }


def _parse_limit(raw):
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, min(limit, MAX_LIMIT))


def _item(title, url, subtitle, meta):
    return {'title': title, 'url': url, 'subtitle': subtitle or '',
            'meta': meta}


def _search_newsroom(query, limit):
    queryset = (
        Campaign.objects.filter(status='PUBLISHED')
        .filter(
            Q(title__icontains=query)
            | Q(subheadline__icontains=query)
            | Q(location__icontains=query)
            | Q(content__icontains=query)
        )
        .select_related('lga')
        .only('id', 'title', 'slug', 'subheadline', 'category',
              'location', 'published_at', 'created_at', 'lga')
        .order_by('-published_at', '-created_at')
    )
    total = queryset.count()
    results = []
    for article in queryset[:limit]:
        subtitle = article.subheadline or article.location \
            or article.get_category_display()
        results.append(_item(
            article.title,
            reverse('campaigns:article_detail',
                    kwargs={'slug': article.slug}),
            subtitle,
            {
                'category': article.get_category_display(),
                'location': article.location or None,
                'lga': article.lga.name if article.lga_id else None,
                'published_at': article.published_at.date().isoformat()
                if article.published_at else None,
            },
        ))
    return results, total


def _search_opportunities(query, limit):
    queryset = (
        Opportunity.objects.filter(status__in=PUBLIC_OPPORTUNITY_STATUSES)
        .filter(
            Q(title__icontains=query)
            | Q(provider__icontains=query)
            | Q(location_text__icontains=query)
            | Q(description__icontains=query)
        )
        .select_related('lga')
        .only('id', 'title', 'slug', 'category', 'provider', 'status',
              'deadline', 'location_text', 'created_at', 'lga')
        .order_by('-created_at')
    )
    total = queryset.count()
    results = []
    for opportunity in queryset[:limit]:
        results.append(_item(
            opportunity.title,
            reverse('core:opportunity_detail',
                    kwargs={'slug': opportunity.slug}),
            opportunity.provider,
            {
                'category': opportunity.get_category_display(),
                'status': opportunity.get_status_display(),
                'deadline': opportunity.deadline.isoformat()
                if opportunity.deadline else None,
                'location': opportunity.location_text or None,
                'lga': opportunity.lga.name if opportunity.lga_id else None,
            },
        ))
    return results, total


def _search_community(query, limit):
    initiatives = (
        CommunityInitiative.objects
        .filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(location_text__icontains=query)
            | Q(responsible_team__icontains=query)
        )
        .select_related('lga')
        .only('id', 'title', 'category', 'status', 'location_text',
              'created_at', 'lga')
        .order_by('-created_at')
    )
    voices = (
        CommunityVoicePost.objects.filter(status='PUBLISHED')
        .filter(
            Q(title__icontains=query)
            | Q(body__icontains=query)
            | Q(attribution__icontains=query)
            | Q(context__icontains=query)
        )
        .select_related('lga')
        .only('id', 'title', 'attribution', 'category', 'published_at',
              'created_at', 'lga')
        .order_by('-published_at', '-created_at')
    )
    total = initiatives.count() + voices.count()

    dated = []
    for initiative in initiatives[:limit]:
        dated.append((initiative.created_at, _item(
            initiative.title,
            reverse('core:community_initiative_detail',
                    kwargs={'pk': initiative.pk}),
            initiative.location_text,
            {
                'kind': 'initiative',
                'category': initiative.get_category_display(),
                'status': initiative.public_status_label,
                'lga': initiative.lga.name if initiative.lga_id else None,
            },
        )))
    voice_url = reverse('core:community_voice')
    for post in voices[:limit]:
        dated.append((post.published_at or post.created_at, _item(
            post.title,
            voice_url,
            post.attribution,
            {
                'kind': 'community_voice',
                'category': post.get_category_display(),
                'lga': post.lga.name if post.lga_id else None,
            },
        )))
    dated.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _when, item in dated[:limit]], total


def _search_pages(query, limit):
    needle = query.casefold()
    results = []
    for url_name, title, subtitle, keywords in PAGE_REGISTRY:
        if needle not in title.casefold() \
                and needle not in keywords.casefold():
            continue
        try:
            url = reverse(url_name)
        except NoReverseMatch:
            continue
        results.append(_item(title, url, subtitle, {'kind': 'page'}))
    return results[:limit], len(results)


def _search_members(query, limit):
    # Match first name, last name, the full name as one phrase, or a
    # multi-word query whose every word matches part of the name
    # (so "Abubakar Nasiru" finds "Nasiru Abubakar").
    match = (
        Q(first_name__icontains=query)
        | Q(last_name__icontains=query)
        | Q(full_name__icontains=query)
    )
    tokens = query.split()
    if len(tokens) > 1:
        token_match = Q()
        for token in tokens:
            token_match &= (
                Q(first_name__icontains=token)
                | Q(last_name__icontains=token)
            )
        match |= token_match

    queryset = (
        User.objects
        .filter(status='VERIFIED', is_active=True, is_superuser=False)
        .annotate(full_name=Concat(
            'first_name', Value(' '), 'last_name',
            output_field=CharField()))
        .filter(match)
        .select_related('lga', 'ward', 'ward__lga', 'role_definition')
        # Privacy floor: contact fields are not even loaded.
        .only('id', 'first_name', 'last_name', 'role', 'status',
              'is_active', 'is_superuser', 'lga', 'ward', 'role_definition')
        .order_by('first_name', 'last_name', 'id')
    )
    total = queryset.count()
    results = []
    for member in queryset[:limit]:
        name = f'{member.first_name} {member.last_name}'.strip()
        title = role_title(member) or member.get_role_display()
        lga_name = member.lga.name if member.lga_id else (
            member.ward.lga.name if member.ward_id and member.ward.lga_id
            else None)
        ward_name = member.ward.name if member.ward_id else None
        # Owner format: small address line under the name,
        # "Nassarawa 1 — Birnin Kebbi" (ward/area — LGA).
        address = ' — '.join(
            part for part in (ward_name, lga_name) if part) or None
        # Public profile URL only for office holders — the exact rule
        # core.views.view_profile enforces (Decision 4). Ordinary
        # members are named in search but have no public page.
        url = None
        if member.role_definition_id:
            url = reverse('core:view_profile',
                          kwargs={'user_id': member.pk})
        subtitle = ' · '.join(part for part in (address, title) if part)
        results.append(_item(
            name, url, subtitle,
            {'role': title, 'lga': lga_name, 'ward': ward_name,
             'address': address},
        ))
    return results, total


class SiteSearchView(PublicAPICacheMixin, APIView):
    # §67: signed-in search (members group) bypasses the cache.
    public_cache_anonymous_only = True
    """Grouped public search across newsroom, opportunities,
    community, static pages and members. See module docstring."""

    authentication_classes = [SessionAuthentication, JWTAuthentication]
    permission_classes = [permissions.AllowAny]
    throttle_classes = [SearchThrottle]

    @extend_schema(
        auth=[],
        parameters=[
            OpenApiParameter(
                name='q', type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY, required=False,
                description='Search text (minimum 2 characters).'),
            OpenApiParameter(
                name='limit', type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY, required=False,
                description='Results per group (default 5, max 10).'),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get_uncached(self, request):
        query = ' '.join(
            (request.query_params.get('q') or '').split()
        )[:MAX_QUERY_LENGTH].strip()
        limit = _parse_limit(request.query_params.get('limit'))

        signed_in = bool(
            request.user and request.user.is_authenticated)

        if len(query) < MIN_QUERY_LENGTH:
            return Response(
                _empty_payload(query, limit, signed_in))

        searches = [
            ('newsroom', _search_newsroom),
            ('opportunities', _search_opportunities),
            ('community', _search_community),
            ('pages', _search_pages),
        ]
        # Owner clarification: member results are for signed-in
        # members only; guests receive no members group at all.
        if signed_in:
            searches.append(('members', _search_members))

        groups = {}
        totals = {}
        for name, search in searches:
            groups[name], totals[name] = search(query, limit)

        return Response({
            'query': query,
            'limit': limit,
            'groups': groups,
            'totals': totals,
        })
