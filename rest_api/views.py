from rest_framework import generics, viewsets, permissions, serializers
from rest_framework.exceptions import NotFound
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Sum, Q
from django.db.models.functions import Length
from django.conf import settings
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes

from campaigns.models import Campaign
from core.models import Opportunity, CommunityInitiative, AdvocacyCampaign, Patron, CommunityReport, ImpactStory
from leadership.models import Zone, LGA, Ward, RoleDefinition
from staff.models import User
from .permissions import IsVerifiedMember, capability_permission, any_capability_permission
from .pagination import LargeListPagination
from .serializers import (
    CampaignSerializer, CampaignListSerializer, OpportunitySerializer, CommunityInitiativeSerializer,
    AdvocacyCampaignSerializer, PatronSerializer, ZoneSerializer, LGASerializer,
    WardSerializer, RoleDefinitionSerializer, LeaderSerializer, UserSerializer,
    RegisterSerializer, ImpactMetricsSerializer, ProfileSerializer, LeadershipSeatSerializer, MemberSerializer, ReportSerializer, ReportCreateSerializer, ArticleWriteSerializer, MediaItemSerializer
)
from core.public_cache import PublicAPICacheMixin  # §63 public API cache

def optional_location_id(request, name):
    value = request.query_params.get(name)
    if value in (None, ''):
        return None
    try:
        return serializers.IntegerField(min_value=1).run_validation(value)
    except serializers.ValidationError as exc:
        raise serializers.ValidationError({name: exc.detail})


class NewsroomListView(PublicAPICacheMixin, generics.ListAPIView):
    serializer_class = CampaignSerializer
    def get_serializer_class(self):
        # §67: light list payload in emergency mode (see serializer).
        if getattr(settings, 'KPN_EMERGENCY_TRAFFIC_CUT', False):
            return CampaignListSerializer
        return CampaignSerializer
    permission_classes = [permissions.AllowAny]
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
    def get_queryset(self):
        queryset = Campaign.objects.filter(status='PUBLISHED').select_related('author','lga','ward').prefetch_related('tags')
        if getattr(settings, 'KPN_EMERGENCY_TRAFFIC_CUT', False):
            queryset = queryset.defer('content', 'content_json').annotate(
                _content_len=Length('content'))
        category = self.request.query_params.get('category')
        tag = self.request.query_params.get('tag','').strip().lower()
        if tag: queryset = queryset.filter(tags__slug=tag).distinct()
        lga = optional_location_id(self.request, 'lga')
        verification = self.request.query_params.get('status')
        search = self.request.query_params.get('q','').strip()
        if category: queryset = queryset.filter(category=category)
        if lga: queryset = queryset.filter(lga_id=lga)
        if verification: queryset = queryset.filter(verification_status=verification)
        if search: queryset = queryset.filter(Q(title__icontains=search)|Q(subheadline__icontains=search)|Q(location__icontains=search))
        return queryset.order_by('-published_at','-created_at')

class NewsroomDetailView(PublicAPICacheMixin, generics.RetrieveAPIView):
    queryset = Campaign.objects.filter(status='PUBLISHED')
    lookup_field = 'slug'

    def get_serializer_class(self):
        from .public_content import CampaignDetailSerializer
        return CampaignDetailSerializer
    permission_classes = [permissions.AllowAny]
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

class OpportunityListView(PublicAPICacheMixin, generics.ListAPIView):
    serializer_class = OpportunitySerializer
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        auth=[],
        parameters=[
            OpenApiParameter(
                name="category", 
                type=OpenApiTypes.STR, 
                location=OpenApiParameter.QUERY, 
                required=False,
                enum=['SCHOLARSHIP', 'GRANT', 'FELLOWSHIP', 'JOB', 'TRAINING']
            )
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        requested_status = self.request.query_params.get('status')
        # Priority 1: VERIFICATION_PENDING listings are public (with a
        # badge, link withheld by the serializer), so they list here
        # alongside OPEN/CLOSING_SOON. CLOSED stays archive-only
        # unless explicitly requested, exactly as before.
        queryset = Opportunity.objects.all() if requested_status == 'all' else Opportunity.objects.filter(status__in=['OPEN','CLOSING_SOON','VERIFICATION_PENDING'])
        if requested_status and requested_status != 'all': queryset = queryset.filter(status=requested_status)
        category = self.request.query_params.get('category')
        if category: queryset = queryset.filter(category=category)
        return queryset.order_by('-is_featured','-created_at')

class CommunityInitiativeListView(PublicAPICacheMixin, generics.ListAPIView):
    queryset = CommunityInitiative.objects.all()
    serializer_class = CommunityInitiativeSerializer
    permission_classes = [permissions.AllowAny]
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

class OpportunityDetailView(PublicAPICacheMixin, generics.RetrieveAPIView):
    queryset = Opportunity.objects.all()
    serializer_class = OpportunitySerializer
    lookup_field = 'slug'
    permission_classes = [permissions.AllowAny]

class CommunityInitiativeDetailView(PublicAPICacheMixin, generics.RetrieveAPIView):
    queryset = CommunityInitiative.objects.all()
    serializer_class = CommunityInitiativeSerializer
    permission_classes = [permissions.AllowAny]

class AdvocacyDetailView(PublicAPICacheMixin, generics.RetrieveAPIView):
    queryset = AdvocacyCampaign.objects.filter(is_active=True)
    serializer_class = AdvocacyCampaignSerializer
    permission_classes = [permissions.AllowAny]

class PatronDetailView(PublicAPICacheMixin, generics.RetrieveAPIView):
    queryset = Patron.objects.filter(is_published=True)
    serializer_class = PatronSerializer
    permission_classes = [permissions.AllowAny]

class CivicListView(PublicAPICacheMixin, generics.ListAPIView):
    serializer_class = CampaignSerializer
    def get_serializer_class(self):
        if getattr(settings, 'KPN_EMERGENCY_TRAFFIC_CUT', False):
            return CampaignListSerializer
        return CampaignSerializer
    def get_queryset(self):
        queryset = Campaign.objects.filter(category='CIVIC', status='PUBLISHED')
        if getattr(settings, 'KPN_EMERGENCY_TRAFFIC_CUT', False):
            queryset = queryset.defer('content', 'content_json').annotate(
                _content_len=Length('content'))
        return queryset
    permission_classes = [permissions.AllowAny]
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

class AdvocacyListView(PublicAPICacheMixin, generics.ListAPIView):
    queryset = AdvocacyCampaign.objects.filter(is_active=True)
    serializer_class = AdvocacyCampaignSerializer
    permission_classes = [permissions.AllowAny]
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

class LeadershipDirectoryView(PublicAPICacheMixin, generics.ListAPIView):
    serializer_class = LeaderSerializer
    permission_classes = [permissions.AllowAny]
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return User.objects.filter(role__in=['STATE', 'ZONAL', 'LGA', 'WARD'])

class PatronListView(PublicAPICacheMixin, generics.ListAPIView):
    queryset = Patron.objects.filter(is_published=True).order_by('patron_type','order','full_name')
    serializer_class = PatronSerializer
    permission_classes = [permissions.AllowAny]
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

class ImpactMetricsView(PublicAPICacheMixin, APIView):
    """Public impact data — §59 (owner, 13 Dec 2026) mirrors the
    public Impact & Metrics page: geographic coverage only, from
    records that are already public. §60: per-LGA verified-
    member counts are served on each LGA row, but no platform-
    wide member total is served. Trusted reporters, report
    counts, ward-presence figures and the measurement metric
    groups are internal (ICT Admin / President)."""
    permission_classes = [permissions.AllowAny]

    @extend_schema(auth=[], responses={200: ImpactMetricsSerializer})
    def get_uncached(self, request):
        from core.coverage import coverage_rows, coverage_totals
        rows = coverage_rows(public=True)
        totals = coverage_totals(rows, include_members_total=False)
        data = {
            "opportunities": Opportunity.objects.filter(
                status__in=('OPEN', 'CLOSING_SOON')).count(),
            "zones_total": Zone.objects.count(),
            "lgas_total": LGA.objects.count(),
            "wards_total": Ward.objects.count(),
            "coverage": {
                'totals': {
                    key: totals[key] for key in (
                        'lgas_total', 'lgas_covered', 'stories',
                        'initiatives', 'promises', 'projects',
                        'opportunities')},
                'lgas': [{
                    'lga': row['lga'].pk,
                    'lga_name': row['lga'].name,
                    'zone_name': (row['lga'].zone.name
                                  if row['lga'].zone_id else None),
                    'slug': row['news_slug'],
                    'members': row['members'],
                    'stories': row['stories'],
                    'initiatives': row['initiatives'],
                    'promises': row['promises'],
                    'projects': row['projects'],
                    'opportunities': row['opportunities'],
                    'strength': row['strength'],
                    'covered': row['covered'],
                    'fill': row['fill'],
                } for row in rows],
            },
        }
        return Response(data)

class ZoneListView(PublicAPICacheMixin, generics.ListAPIView):
    queryset = Zone.objects.all()
    serializer_class = ZoneSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = LargeListPagination
    @extend_schema(auth=[])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

class LGAListView(PublicAPICacheMixin, generics.ListAPIView):
    serializer_class = LGASerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = LargeListPagination

    @extend_schema(
        auth=[],
        parameters=[
            OpenApiParameter(name="zone", type=OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=False)
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        queryset = LGA.objects.all()
        zone = optional_location_id(self.request, 'zone')
        if zone:
            queryset = queryset.filter(zone_id=zone)
        return queryset

class WardListView(PublicAPICacheMixin, generics.ListAPIView):
    serializer_class = WardSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = LargeListPagination

    @extend_schema(
        auth=[],
        parameters=[
            OpenApiParameter(name="lga", type=OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=False)
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        queryset = Ward.objects.all()
        lga = optional_location_id(self.request, 'lga')
        if lga:
            queryset = queryset.filter(lga_id=lga)
        return queryset

class RoleDefinitionListView(PublicAPICacheMixin, generics.ListAPIView):
    serializer_class = RoleDefinitionSerializer
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        auth=[],
        parameters=[
            OpenApiParameter(
                name="tier", 
                type=OpenApiTypes.STR, 
                location=OpenApiParameter.QUERY, 
                required=False,
                enum=['STATE', 'ZONAL', 'LGA', 'WARD']
            )
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        queryset = RoleDefinition.objects.all()
        tier = self.request.query_params.get('tier')
        if tier:
            queryset = queryset.filter(tier=tier)
        return queryset

class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        # Match the documented response: actual identity/status, not the write-form serializer.
        return Response(UserSerializer(user, context=self.get_serializer_context()).data, status=201)
    
    @extend_schema(
        auth=[],
        responses={201: UserSerializer}
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

class MeView(generics.RetrieveAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Authorization", 
                description="Bearer <access_token>", 
                required=True, 
                type=OpenApiTypes.STR, 
                location=OpenApiParameter.HEADER
            )
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_object(self):
        return self.request.user


class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = ProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


# =========================================================
# TRACK B: ANDROID REQUIRED API EXTENSIONS
# =========================================================

class MediaPipelineView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, capability_permission('REVIEW_ARTICLES')]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        pending_count = Campaign.objects.filter(status='DRAFT').count()
        published_count = Campaign.objects.filter(status='PUBLISHED').count()
        active_campaigns = Campaign.objects.filter(status='PUBLISHED', category='CIVIC').count()
        trusted_reporters = User.objects.filter(status='VERIFIED', is_trusted_reporter=True).count()
        
        return Response({
            "pending_review": pending_count,
            "published_news": published_count,
            "active_campaigns": active_campaigns,
            "trusted_reporters": trusted_reporters
        })

class VPOversightView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, capability_permission('VIEW_OVERSIGHT')]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        zonal_directors = User.objects.filter(role='ZONAL', status='VERIFIED').count()
        lga_coordinators = User.objects.filter(role='LGA', status='VERIFIED').count()
        
        from staff.models import DisciplinaryAction
        from core.models import Report
        return Response({
            "zonal_directors_active": zonal_directors,
            "lga_coordinators_active": lga_coordinators,
            "disciplinary_cases": DisciplinaryAction.objects.filter(status='PENDING').count(),
            "operational_reports": Report.objects.count()
        })

class LeadershipSeatListView(PublicAPICacheMixin, APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(auth=[], responses={200: LeadershipSeatSerializer(many=True)})
    def get_uncached(self, request):
        from django.shortcuts import get_object_or_404
        from .leadership_read_model import leadership_seats
        from rest_framework.exceptions import ValidationError
        from .pagination import StandardPagination
        from .serializers import LeadershipSeatSerializer
        tier = request.query_params.get('tier')
        seat_status = request.query_params.get('status', 'FILLED')
        if tier and tier not in {'STATE','ZONAL','LGA','WARD'}:
            raise ValidationError({'tier': 'Use STATE, ZONAL, LGA or WARD.'})
        if seat_status not in {'FILLED','VACANT','all'}:
            raise ValidationError({'status': 'Use FILLED, VACANT or all.'})
        if seat_status in {'VACANT','all'} and not tier:
            raise ValidationError({'tier': 'A tier is required when requesting vacant seats.'})
        zone = get_object_or_404(Zone, pk=optional_location_id(request, 'zone')) if request.query_params.get('zone') else None
        lga = get_object_or_404(LGA.objects.select_related('zone'), pk=optional_location_id(request, 'lga')) if request.query_params.get('lga') else None
        ward = get_object_or_404(Ward.objects.select_related('lga__zone'), pk=optional_location_id(request, 'ward')) if request.query_params.get('ward') else None
        if lga and zone and lga.zone_id != zone.id:
            raise ValidationError({'lga': 'The selected LGA is outside the selected zone.'})
        if ward and lga and ward.lga_id != lga.id:
            raise ValidationError({'ward': 'The selected ward is outside the selected LGA.'})
        if ward and zone and ward.lga.zone_id != zone.id:
            raise ValidationError({'ward': 'The selected ward is outside the selected zone.'})
        if seat_status in {'VACANT','all'}:
            requirements = {'ZONAL': zone, 'LGA': lga, 'WARD': ward or lga}
            if tier in requirements and not requirements[tier]:
                raise ValidationError({'scope': f'{tier} vacancies require a location scope.'})
        rows = leadership_seats(tier, zone, lga, ward, seat_status, request)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(LeadershipSeatSerializer(page, many=True).data)

class RegistrationVacantRolesView(PublicAPICacheMixin, APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    def get_uncached(self, request):
        from django.shortcuts import get_object_or_404
        from rest_framework.exceptions import ValidationError
        from staff.services.vacancy import vacant_roles
        zone = get_object_or_404(Zone, pk=optional_location_id(request, 'zone')) if request.query_params.get('zone') else None
        lga = get_object_or_404(LGA.objects.select_related('zone'), pk=optional_location_id(request, 'lga')) if request.query_params.get('lga') else None
        ward = get_object_or_404(Ward.objects.select_related('lga__zone'), pk=optional_location_id(request, 'ward')) if request.query_params.get('ward') else None
        if lga and zone and lga.zone_id != zone.id:
            raise ValidationError({'lga':'The selected LGA is outside the selected zone.'})
        if ward and lga and ward.lga_id != lga.id:
            raise ValidationError({'ward':'The selected ward is outside the selected LGA.'})
        if ward and zone and ward.lga.zone_id != zone.id:
            raise ValidationError({'ward':'The selected ward is outside the selected zone.'})
        roles = vacant_roles(zone=zone,lga=lga,ward=ward)
        labels={'STATE':'State Executive','ZONAL':'Senatorial Director','LGA':'LGA Network Lead','WARD':'Ward Leader'}
        tiers=[]
        for tier in ('STATE','ZONAL','LGA','WARD'):
            count=sum(role['tier']==tier for role in roles)
            if count and (tier!='WARD' or ward): tiers.append({'tier':tier,'label':labels[tier],'vacant':count})
        return Response({'vacant_roles':roles,'tiers':tiers})

class MemberListView(generics.ListAPIView):
    serializer_class = MemberSerializer
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, capability_permission('VIEW_MEMBERS')]
    def get_queryset(self):
        # §32 Decision 3: the API member list follows the same shared
        # directory rules as the web directory (directory_members_qs).
        from staff.services.member_admin import directory_members_qs
        queryset=directory_members_qs(self.request.user)
        requested_status=self.request.query_params.get('status')
        if requested_status: queryset=queryset.filter(status=requested_status)
        gender=self.request.query_params.get('gender')
        if gender: queryset=queryset.filter(gender=gender)
        for field in ('zone','lga','ward'):
            value=self.request.query_params.get(field)
            if value:
                try:queryset=queryset.filter(**{field+'_id':int(value)})
                except (ValueError,TypeError):return queryset.none()
        tier=self.request.query_params.get('tier')
        if tier:queryset=queryset.filter(role=tier)
        # Round 2 (screen 114): wing filter, server-side. The web's
        # women's wing is its female members (gender='F', as the staff
        # dashboards count them); 'men' is the symmetric filter.
        wing=self.request.query_params.get('wing')
        if wing:
            wing_gender={'women':'F','men':'M'}.get(wing.lower())
            if wing_gender is None:return queryset.none()
            queryset=queryset.filter(gender=wing_gender)
        query=self.request.query_params.get('search','').strip()
        if query:
            from django.db.models import Q
            queryset=queryset.filter(Q(first_name__icontains=query)|Q(last_name__icontains=query)|Q(username__icontains=query)|Q(phone__icontains=query)|Q(email__icontains=query))
        return queryset

class PendingMemberListView(generics.ListAPIView):
    serializer_class = MemberSerializer
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, capability_permission('REVIEW_APPLICANTS')]
    def get_queryset(self):
        from staff.services.member_admin import pending_applicants_qs
        queryset=pending_applicants_qs(self.request.user)
        # App 2.0.5: ?tier=STATE|ZONAL|LGA|WARD filters by the tier of
        # the role the applicant APPLIED for — the applicant's
        # role_definition tier, falling back to their role code when no
        # role definition is attached (the same precedence
        # member_admin.assert_can_decide uses). Unknown tier values are
        # ignored (the unfiltered pending list is returned) rather than
        # erroring, so a client typo never hides the review queue.
        tier=self.request.query_params.get('tier')
        if tier in {'STATE','ZONAL','LGA','WARD'}:
            queryset=queryset.filter(Q(role_definition__tier=tier)|Q(role_definition__isnull=True,role=tier))
        return queryset

class MemberDetailView(generics.RetrieveAPIView):
    serializer_class = MemberSerializer
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, capability_permission('VIEW_MEMBERS')]
    def get_queryset(self):
        # §32 Decision 3: member detail follows the directory rules —
        # an out-of-area or unauthorised ID simply does not resolve.
        from staff.services.member_admin import directory_members_qs
        return directory_members_qs(self.request.user)

class MemberDecisionView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, capability_permission('REVIEW_APPLICANTS')]
    def post(self,request,pk):
        from staff.services.member_admin import decide_application,MemberDecisionError
        # Round 2 (screen 70): an optional decision note is accepted
        # as `note` (the app's field name) as well as the long-standing
        # `reason`; both go to the same decide_application service the
        # web member decision flow uses, which stores it as the
        # applicant's archive_reason on rejection.
        try: member=decide_application(request.user,pk,serializers.ChoiceField(choices=['approve','reject']).run_validation(request.data.get('decision')),serializers.CharField(allow_blank=True,max_length=2000).run_validation(request.data.get('note',request.data.get('reason',''))))
        except User.DoesNotExist: raise NotFound('Applicant not found.')
        except MemberDecisionError as exc:
            from rest_framework.exceptions import PermissionDenied,ValidationError
            if exc.code in {'permission_denied','outside_jurisdiction','tier_ceiling'}: raise PermissionDenied(exc.message,code=exc.code)
            raise ValidationError({'non_field_errors':[exc.message]})
        return Response(MemberSerializer(member,context={'request':request}).data)

class ReportListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, any_capability_permission('SUBMIT_REPORTS','REVIEW_REPORTS','OVERSIGHT_REPORTS')]
    def get_serializer_class(self): return ReportCreateSerializer if self.request.method=='POST' else ReportSerializer
    def get_queryset(self):
        from core.services.reports import reports_for
        queryset=reports_for(self.request.user)
        requested=self.request.query_params.get('status')
        if requested: queryset=queryset.filter(status=requested)
        return queryset
    def create(self,request,*args,**kwargs):
        from leadership.capabilities import capabilities_for
        from core.services.reports import create_report,ReportWorkflowError
        from rest_framework.exceptions import PermissionDenied,ValidationError
        if 'SUBMIT_REPORTS' not in capabilities_for(request.user): raise PermissionDenied('Your role cannot submit hierarchical reports.')
        serializer=ReportCreateSerializer(data=request.data); serializer.is_valid(raise_exception=True)
        data=dict(serializer.validated_data)
        # Round 2 (screen 73): report_type / submitted_to are derived
        # by the workflow from the submitter. When the client sends
        # them they must match the derived values exactly.
        sent_type=data.pop('report_type',None); sent_recipient=data.pop('submitted_to',None)
        if sent_type is not None or sent_recipient is not None:
            from core.services.reports import recipient_for,report_type_for
            if sent_type is not None and sent_type!=report_type_for(request.user):
                raise ValidationError({'report_type':['This report type does not match your reporting line.']})
            if sent_recipient is not None:
                derived=recipient_for(request.user)
                if derived is None or sent_recipient!=derived.pk:
                    raise ValidationError({'submitted_to':['This recipient does not match your reporting line.']})
        try: report=create_report(request.user,**data)
        except ReportWorkflowError as exc:
            if exc.code=='permission_denied': raise PermissionDenied(exc.message,code=exc.code)
            raise ValidationError({exc.field or 'non_field_errors':[exc.message]})
        return Response(ReportSerializer(report).data,status=201)

class ReportDetailView(generics.RetrieveAPIView):
    serializer_class = ReportSerializer
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, any_capability_permission('SUBMIT_REPORTS','REVIEW_REPORTS','OVERSIGHT_REPORTS')]
    def get_queryset(self):
        from core.services.reports import reports_for
        return reports_for(self.request.user)

class ReportRecipientView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, capability_permission('SUBMIT_REPORTS')]
    def get(self,request):
        from core.services.reports import recipient_for,report_type_for,ReportWorkflowError
        from leadership.access import role_title
        from rest_framework.exceptions import ValidationError
        try: recipient=recipient_for(request.user)
        except ReportWorkflowError as exc: raise ValidationError({exc.field or 'non_field_errors':[exc.message]})
        if not recipient: raise ValidationError({'submitted_to':['No verified recipient is set up for your area yet. Contact your lead.']})
        return Response({'report_type':report_type_for(request.user),'recipient':{'id':recipient.id,'name':recipient.get_full_name(),'role_title':role_title(recipient)}})

class ReportReviewView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, any_capability_permission('REVIEW_REPORTS','OVERSIGHT_REPORTS')]
    def post(self,request,pk):
        from core.services.reports import review_report,ReportWorkflowError
        from rest_framework.exceptions import PermissionDenied,ValidationError
        raw_action=str(request.data.get('action','')).lower()
        action={'approve':'APPROVED','approved':'APPROVED','flag':'FLAGGED','flagged':'FLAGGED','reject':'REJECTED','rejected':'REJECTED'}.get(raw_action,raw_action.upper())
        notes=serializers.CharField(allow_blank=True,max_length=20000).run_validation(request.data.get('notes',''))
        try: report,child=review_report(request.user,pk,action,notes)
        except __import__('core.models',fromlist=['Report']).Report.DoesNotExist: raise NotFound('Report not found.')
        except ReportWorkflowError as exc:
            if exc.code=='permission_denied': raise PermissionDenied(exc.message,code=exc.code)
            raise ValidationError({exc.field or 'non_field_errors':[exc.message]})
        data=ReportSerializer(report).data; data['escalated_report']=ReportSerializer(child).data if child else None
        return Response(data)

class ReportEscalateView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedMember, any_capability_permission('REVIEW_REPORTS','OVERSIGHT_REPORTS')]
    def post(self,request,pk):
        from core.models import Report
        from core.services.reports import reports_for,can_review,escalate_report,ReportWorkflowError
        from rest_framework.exceptions import PermissionDenied,ValidationError
        report=reports_for(request.user).filter(pk=pk).first()
        if not report: raise NotFound('Report not found.')
        if not can_review(request.user,report): raise PermissionDenied('You do not have permission to escalate this report.')
        if not report.can_be_escalated(): raise ValidationError({'non_field_errors':['Only an approved, un-escalated Ward or LGA report can be escalated.']})
        try: child=escalate_report(report,request.user)
        except ReportWorkflowError as exc: raise ValidationError({exc.field or 'non_field_errors':[exc.message]})
        return Response(ReportSerializer(child).data,status=201)

class MyArticleListCreateView(generics.ListCreateAPIView):
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('WRITE_ARTICLES')]
    def get_serializer_class(self): return ArticleWriteSerializer if self.request.method=='POST' else CampaignSerializer
    def get_queryset(self): return Campaign.objects.filter(author=self.request.user).select_related('author','lga','ward').order_by('-updated_at')
    def perform_create(self,serializer):
        from django.utils.text import slugify
        base=slugify(serializer.validated_data['title']) or 'article'; slug=base; n=2
        while Campaign.objects.filter(slug=slug).exists(): slug=f'{base}-{n}'; n+=1
        serializer.save(author=self.request.user,slug=slug,status='DRAFT')

class MyArticleDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class=ArticleWriteSerializer
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('WRITE_ARTICLES')]
    def get_queryset(self): return Campaign.objects.filter(author=self.request.user)
    def perform_update(self,serializer):
        article=self.get_object()
        if article.status in {'PUBLISHED','PENDING'}:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'non_field_errors':['Published or pending articles cannot be edited.']})
        serializer.save(status='DRAFT' if article.status=='REJECTED' else article.status,rejection_note='' if article.status=='REJECTED' else article.rejection_note)
    def perform_destroy(self,instance):
        if instance.status in {'PUBLISHED','PENDING'}:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'non_field_errors':['Cannot delete a published or pending article.']})
        # KPN Media Phase 1: articles with a Story ID or story records
        # are part of the permanent archive — archive, never delete.
        from campaigns.services import ProtectedArticleError, delete_campaign
        try:
            delete_campaign(instance)
        except ProtectedArticleError as exc:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'non_field_errors':[str(exc)]})

class ArticleSubmitView(APIView):
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('WRITE_ARTICLES')]
    def post(self,request,pk):
        from rest_framework.exceptions import ValidationError
        article=Campaign.objects.filter(pk=pk,author=request.user).first()
        if not article: raise NotFound('Article not found.')
        if article.status!='DRAFT': raise ValidationError({'non_field_errors':['Only draft articles can be submitted for review.']})
        if not article.content_json and not article.content.strip(): raise ValidationError({'content':['Article body is empty.']})
        article.status='PENDING'; article.save(update_fields=['status'])
        return Response(CampaignSerializer(article,context={'request':request}).data)

class ArticleReviewListView(generics.ListAPIView):
    queryset=Campaign.objects.filter(status='PENDING').select_related('author','lga','ward').order_by('-updated_at')
    serializer_class=CampaignSerializer
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('REVIEW_ARTICLES')]

class ArticleDecisionView(APIView):
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('REVIEW_ARTICLES')]
    def post(self,request,pk):
        from django.utils import timezone
        from rest_framework.exceptions import ValidationError
        article=Campaign.objects.filter(pk=pk,status='PENDING').first()
        if not article: raise NotFound('Pending article not found.')
        action=serializers.CharField(max_length=32).run_validation(request.data.get('action')); note=serializers.CharField(allow_blank=True,max_length=20000).run_validation(request.data.get('note','')).strip()
        if action=='publish':
            # Single publishing service (Phase 1): allocates the permanent
            # Story ID in the same transaction; failure leaves the article
            # PENDING and recoverable.
            from campaigns.services import publish_campaign
            from story_intelligence.services import ConsentRequiredError
            try: publish_campaign(article,request.user)
            except ConsentRequiredError as exc: raise ValidationError({'non_field_errors':[str(exc)]})
            except Exception: raise ValidationError({'non_field_errors':['Publishing failed and nothing was changed. The article is still pending — please try again.']})
            return Response(CampaignSerializer(article,context={'request':request}).data)
        elif action in {'return','reject'}:
            if not note: raise ValidationError({'note':['An editor note is required.']})
            article.status='REJECTED'; article.rejection_note=note
        else: raise ValidationError({'action':['Use publish or return.']})
        article.save(); return Response(CampaignSerializer(article,context={'request':request}).data)

class ArticleArchiveView(APIView):
    """Archive a published article (KPN Media Phase 1): it leaves public
    view but its record, Story ID and story history are preserved."""
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('WRITE_ARTICLES')]
    def post(self,request,pk):
        from rest_framework.exceptions import ValidationError
        from leadership.capabilities import capabilities_for
        article=Campaign.objects.filter(pk=pk).first()
        if not article or (article.author_id!=request.user.pk and 'ALL_ARTICLES' not in capabilities_for(request.user)): raise NotFound('Article not found.')
        if article.status!='PUBLISHED': raise ValidationError({'non_field_errors':['Only published articles can be archived.']})
        from campaigns.services import archive_campaign
        archive_campaign(article,actor=request.user)
        return Response(CampaignSerializer(article,context={'request':request}).data)

class ArticleRestoreView(APIView):
    """Restore an archived article to PUBLISHED with its Story ID intact."""
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('WRITE_ARTICLES')]
    def post(self,request,pk):
        from rest_framework.exceptions import ValidationError
        from leadership.capabilities import capabilities_for
        article=Campaign.objects.filter(pk=pk).first()
        if not article or (article.author_id!=request.user.pk and 'ALL_ARTICLES' not in capabilities_for(request.user)): raise NotFound('Article not found.')
        if article.status!='ARCHIVED': raise ValidationError({'non_field_errors':['Only archived articles can be restored.']})
        from campaigns.services import restore_campaign
        restore_campaign(article,actor=request.user)
        return Response(CampaignSerializer(article,context={'request':request}).data)

class MyMediaListCreateView(generics.ListCreateAPIView):
    serializer_class=MediaItemSerializer
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('UPLOAD_MEDIA')]
    def get_queryset(self):
        from media.models import MediaItem
        return MediaItem.objects.filter(uploaded_by=self.request.user)
    def perform_create(self,serializer):
        from leadership.access import role_title
        director=role_title(self.request.user)=='Director of Media & Communications'
        serializer.save(uploaded_by=self.request.user,status='APPROVED' if director else 'PENDING',approved_by=self.request.user if director else None)

class MediaReviewListView(generics.ListAPIView):
    serializer_class=MediaItemSerializer
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('REVIEW_MEDIA')]
    def get_queryset(self):
        from media.models import MediaItem
        return MediaItem.objects.filter(status='PENDING')

class MediaDecisionView(APIView):
    permission_classes=[permissions.IsAuthenticated,IsVerifiedMember,capability_permission('REVIEW_MEDIA')]
    def post(self,request,pk):
        from media.models import MediaItem
        from rest_framework.exceptions import ValidationError
        item=MediaItem.objects.filter(pk=pk,status='PENDING').first()
        if not item: raise NotFound('Pending media item not found.')
        action=serializers.CharField(max_length=32).run_validation(request.data.get('action'))
        if action=='approve': item.status='APPROVED'; item.approved_by=request.user
        elif action=='reject': item.status='REJECTED'; item.approved_by=None
        else: raise ValidationError({'action':['Use approve or reject.']})
        item.save(update_fields=['status','approved_by','updated_at']); return Response(MediaItemSerializer(item,context={'request':request}).data)
