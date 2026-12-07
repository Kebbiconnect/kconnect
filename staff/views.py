from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import models
from django.db.models import Q, Sum
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.core.mail import send_mail
from django.conf import settings
from django_ratelimit.decorators import ratelimit
from .models import User, DisciplinaryAction, WomensProgram, YouthProgram, WelfareProgram, CommunityOutreach, WardMeeting, WardMeetingAttendance, Announcement
from .decorators import specific_role_required, strict_role_required, role_required, approved_leader_required, dashboard_access_required
from .forms import MemberMobilizationFilterForm, CommunityOutreachForm, WardMeetingForm, WardMeetingAttendanceForm, AnnouncementForm
from leadership.models import Zone, LGA, Ward, RoleDefinition
from leadership.roles import canonical_role_title
from core.models import Report
from campaigns.models import Campaign
from media.models import MediaItem
from events.models import Event

def login_view(request):
    if request.user.is_authenticated:
        return redirect('staff:dashboard')
    
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            if user.status == 'VERIFIED':
                login(request, user)
                messages.success(request, f'Welcome back, {user.get_full_name()}!')
                return redirect('staff:dashboard')
            elif user.status == 'PENDING':
                messages.warning(request, 'Your account is pending verification. Please wait for admin approval.')
            elif user.status == 'UNDER_REVIEW':
                messages.warning(request, 'Your account is currently under review by the verification team.')
            elif user.status == 'REJECTED':
                messages.error(request, 'Your account registration was rejected. Please contact support.')
            elif user.status == 'SUSPENDED':
                messages.error(request, 'Your account has been suspended. Contact admin for more information.')
        else:
            messages.error(request, 'Invalid username or password.')
    
    return render(request, 'staff/login.html')

from django.views.decorators.http import require_POST


@require_POST
def logout_view(request):
    # §32 A-18: logout changes state, so it is POST-only (CSRF-protected
    # form in templates/base.html). A GET returns 405 and logs nobody out.
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('core:home')

@ratelimit(key='ip', rate='5/h', method='POST', block=True)
def register(request):
    if request.user.is_authenticated:
        return redirect('staff:dashboard')
    
    if request.method == 'POST':
        # Website and native registration now use the same validated contract.
        from rest_api.serializers import RegisterSerializer
        from django.db import IntegrityError
        payload={key:request.POST.get(key, '') for key in ('username','email','first_name','last_name','phone','gender','bio')}
        payload.update(password=request.POST.get('password1'), password_confirm=request.POST.get('password2'))
        for key in ('zone','lga','ward','role_definition'):
            if request.POST.get(key): payload[key]=request.POST[key]
        if request.FILES.get('photo'): payload['photo']=request.FILES['photo']
        serializer=RegisterSerializer(data=payload)
        serializer_valid=serializer.is_valid()
        # §38c (owner, 2 Dec 2026): the form's single acceptance
        # checkbox (Code of Conduct + Privacy Policy) is enforced
        # server-side too, not only by the browser's required flag.
        # (It is enforced here, not in the serializer: DRF form parsing
        # cannot tell an absent checkbox from an explicit false, and
        # the app — which has no acceptance element — registers
        # through the serializer alone.)
        terms_accepted=bool(request.POST.get('agree_terms'))
        if not serializer_valid or not terms_accepted:
            # §32 A-07: redisplay the SAME form with each error beside its
            # field and the user's safe entries kept. Passwords are never
            # put back into the page. Serializer field names are mapped to
            # the template's field names (password -> password1, etc.).
            field_map = {'password': 'password1',
                         'password_confirm': 'password2'}
            form_errors = {}
            for field, errors in serializer.errors.items():
                form_errors.setdefault(field_map.get(field, field), []).extend(
                    str(e) for e in errors)
            if not terms_accepted:
                form_errors['agree_terms']=['You must accept the Code of Conduct and the Privacy Policy to register.']
            for error in form_errors.pop('non_field_errors', []):
                messages.error(request, error)
            safe_values = {k: v for k, v in payload.items()
                           if k not in ('password', 'password_confirm', 'photo')}
            return render(request, 'staff/register.html', {
                'zones': Zone.objects.all(),
                'lgas': LGA.objects.all(),
                'wards': Ward.objects.all(),
                'role_definitions': RoleDefinition.objects.all(),
                'form_values': safe_values,
                'form_errors': form_errors,
            })
        try:
            user=serializer.save()
        except Exception as exc:
            import logging
            logging.getLogger(__name__).error('Registration persistence failed; error type=%s', type(exc).__name__)
            messages.error(request, 'Registration could not be completed. Please retry or contact support.')
            return redirect('staff:register')
        messages.success(request, 'Registration successful! Your leadership application is pending approval.')
        from telegram_integration.permissions import requires_telegram
        if requires_telegram(user):
            return render(request, 'telegram_integration/post_register_telegram.html', {'user':user})
        return redirect('staff:login')

    zones = Zone.objects.all()
    lgas = LGA.objects.all()
    wards = Ward.objects.all()
    role_definitions = RoleDefinition.objects.all()
    
    context = {
        'zones': zones,
        'lgas': lgas,
        'wards': wards,
        'role_definitions': role_definitions,
    }
    return render(request, 'staff/register.html', context)

@login_required
def dashboard(request):
    user = request.user
    
    from telegram_integration.permissions import check_dashboard_access
    access = check_dashboard_access(user)
    
    if not access['allowed']:
        if access['reason'] == 'not_verified':
            messages.warning(request, 'Your account is pending verification.')
            return render(request, 'staff/pending_approval.html')
        elif access['reason'] == 'telegram_required':
            return render(request, 'telegram_integration/gate.html', {'user': user})
    
    if user.role == 'GENERAL':
        return redirect('staff:general_member_dashboard')
    
    if user.role_definition:
        role_title = canonical_role_title(user.role_definition.title)
        
        role_mapping = {
        # ── State Executive Team ──────────────────────────────────────────
        'President':                                    'president_dashboard',
        'Vice President':                               'vice_president_dashboard',
        'General Secretary':                            'general_secretary_dashboard',
        'Assistant General Secretary':                  'assistant_general_secretary_dashboard',
        'Director of Monitoring & Compliance':          'state_supervisor_dashboard',
        'Director of Legal Affairs & Ethics':           'legal_ethics_adviser_dashboard',
        'Director of Finance':                          'treasurer_dashboard',
        'Finance Operations Officer':                   'financial_secretary_dashboard',
        'Director of Community Engagement':             'director_of_mobilization_dashboard',
        'Assistant Director of Community Engagement':   'assistant_director_of_mobilization_dashboard',
        'Director of Programmes & Events':              'organizing_secretary_dashboard',
        'Assistant Director of Programmes & Events':    'assistant_organizing_secretary_dashboard',
        'Director of Audit & Accountability':           'auditor_general_dashboard',
        'Director of Member Support & Welfare':         'welfare_officer_dashboard',
        'Director of Youth Development':                'youth_empowerment_officer_dashboard',
        'Director of Women\'s Development':             'women_leader_dashboard',
        'Assistant Director of Women\'s Development':   'assistant_women_leader_dashboard',
        'Director of Media & Communications':           'media_director_dashboard',
        'Assistant Director of Media & Communications': 'assistant_media_director_dashboard',
        'Director of Public Relations & Partnerships':  'pr_officer_dashboard',
        # ── Senatorial (Zonal) Level ─────────────────────────────────────
        'Senatorial Director':                          'zonal_coordinator_dashboard',
        'Senatorial Administrative Officer':            'zonal_secretary_dashboard',
        'Senatorial Communications Officer':            'zonal_publicity_officer_dashboard',
        # ── LGA Level ────────────────────────────────────────────────────
        'LGA Network Lead':                             'lga_coordinator_dashboard',
        'LGA Administrative Officer':                   'lga_secretary_dashboard',
        'LGA Programmes Officer':                       'lga_organizing_secretary_dashboard',
        'LGA Finance Officer':                          'lga_treasurer_dashboard',
        'LGA Communications Officer':                   'lga_publicity_officer_dashboard',
        'LGA Monitoring Officer':                       'lga_supervisor_dashboard',
        'LGA Women\'s Development Officer':             'lga_women_leader_dashboard',
        'LGA Member Support Officer':                   'lga_welfare_officer_dashboard',
        'LGA Community Engagement Officer':             'lga_contact_mobilization_dashboard',
        'LGA Adviser':                                  'lga_adviser_dashboard',
        # ── Ward Level ───────────────────────────────────────────────────
        'Ward Community Lead':                          'ward_coordinator_dashboard',
        'Ward Administrative Officer':                  'ward_secretary_dashboard',
        'Ward Programmes Officer':                      'ward_organizing_secretary_dashboard',
        'Ward Finance Officer':                         'ward_treasurer_dashboard',
        'Ward Communications Officer':                  'ward_publicity_officer_dashboard',
        'Ward Monitoring Officer':                      'ward_supervisor_dashboard',
        'Ward Community Support Officer':               'ward_financial_secretary_dashboard',
        'Ward Adviser':                                 'ward_adviser_dashboard',
    }
        
        dashboard_name = role_mapping.get(role_title)
        if dashboard_name:
            return redirect(f'staff:{dashboard_name}')
    
    # Consistency Rounds C+D — the leader's own LGA on the Kebbi map
    # (their own record only; no new data access).
    from core.dashboard_charts import member_lga_map
    context = {
        'user': user,
        'role_title': canonical_role_title(user.role_definition.title) if user.role_definition else 'Leader',
        'my_lga_map': member_lga_map(user),
    }

    return render(request, 'staff/dashboard.html', context)

@login_required
@dashboard_access_required
def general_member_dashboard(request):
    """Dashboard for general members with announcements and motivational content"""
    user = request.user
    
    if user.status != 'VERIFIED':
        messages.warning(request, 'Your account is pending verification.')
        return render(request, 'staff/pending_approval.html')
    
    if user.role != 'GENERAL':
        return redirect('staff:dashboard')
    
    from campaigns.models import Campaign
    from staff.models import Announcement
    
    latest_campaigns = Campaign.objects.filter(status='PUBLISHED').order_by('-published_at')[:3]

    # Consistency Rounds C+D — the member's own footprint: counts of
    # their own submissions only, plus their own LGA on the Kebbi map.
    from core.dashboard_charts import member_lga_map
    from core.models import CommunityReport
    context = {
        'latest_campaigns': latest_campaigns,
        'my_reports_count': CommunityReport.objects.filter(submitted_by=user).count(),
        'my_articles_count': Campaign.objects.filter(author=user).count(),
        'my_lga_map': member_lga_map(user),
    }

    return render(request, 'staff/dashboards/general_member.html', context)

@login_required
def profile(request):
    # §32 W-01: username and location are read-only here. Profile
    # submissions ignore username/zone/lga/ward entirely (ProfileForm
    # has no such fields); location changes happen only through
    # staff.services.assignments by an authorised user. Other fields
    # are saved through the validated ProfileForm, and failures show a
    # generic message — never raw exception text.
    import logging
    logger = logging.getLogger(__name__)
    from .forms import ProfileForm

    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            try:
                form.save()
            except Exception:
                logger.exception('Profile save failed for user pk=%s', request.user.pk)
                messages.error(request, 'Your profile could not be updated. Please try again.')
                return redirect('staff:profile')
            messages.success(request, 'Profile updated successfully!')
            return redirect('staff:profile')
        for field, errors in form.errors.items():
            label = form.fields[field].label or field.replace('_', ' ').title() if field in form.fields else 'Profile'
            for error in errors:
                messages.error(request, f'{label}: {error}')
        return redirect('staff:profile')

    context = {
        'can_upload_photo': True,
    }
    return render(request, 'staff/profile.html', context)

@login_required
def change_password(request):
    if request.method == 'POST':
        old_password = request.POST.get('old_password')
        new_password1 = request.POST.get('new_password1')
        new_password2 = request.POST.get('new_password2')
        
        if not request.user.check_password(old_password):
            messages.error(request, 'Current password is incorrect.')
            return redirect('staff:change_password')
        
        if new_password1 != new_password2:
            messages.error(request, 'New passwords do not match.')
            return redirect('staff:change_password')

        # §32 A-07: the shared password policy (AUTH_PASSWORD_VALIDATORS:
        # minimum 8 characters, no common passwords) applies here too.
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError
        try:
            validate_password(new_password1, user=request.user)
        except DjangoValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
            return redirect('staff:change_password')
        
        request.user.set_password(new_password1)
        request.user.save()
        
        login(request, request.user)
        
        messages.success(request, 'Your password has been changed successfully!')
        return redirect('staff:profile')
    
    return render(request, 'staff/change_password.html')

@ratelimit(key='ip', rate='5/h', method='POST', block=True)
def forgot_password(request):
    import logging
    logger = logging.getLogger(__name__)

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()

        try:
            user = User.objects.get(email__iexact=email)

            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))

            # Build reset link — use SITE_URL env var in production to ensure correct domain
            site_url = getattr(settings, 'SITE_URL', '').rstrip('/')
            if site_url:
                reset_link = f'{site_url}/account/reset-password/{uid}/{token}/'
            else:
                reset_link = request.build_absolute_uri(
                    f'/account/reset-password/{uid}/{token}/'
                )

            try:
                from staff.emails import send_password_reset_email
                sent = send_password_reset_email(user, reset_link)
                if sent != 1:
                    raise RuntimeError('Email provider did not accept the reset message.')
                logger.info('Password reset email accepted for user pk=%s', user.pk)
            except Exception:
                # Log a sanitized error — never expose credentials or provider details
                logger.exception(
                    'Password reset email delivery failed for user pk=%s. '
                    'Check email backend configuration and LOCKALLY_* environment variables.',
                    user.pk,
                )
                # §32 A-07: fall through to the SAME generic response used
                # for unknown addresses. A distinct delivery-failure message
                # would reveal that this account exists.

        except User.DoesNotExist:
            # Return the same generic message to prevent email enumeration
            pass

        # Always show the same success message regardless of whether the email exists
        # This prevents user enumeration attacks
        messages.success(
            request,
            'If an account with that email exists, password reset instructions have been sent.'
        )
        return redirect('staff:login')

    return render(request, 'staff/forgot_password.html')

@ratelimit(key='ip', rate='5/h', method='POST', block=True)
def reset_password(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    
    if user is not None and default_token_generator.check_token(user, token):
        if request.method == 'POST':
            password1 = request.POST.get('password1')
            password2 = request.POST.get('password2')
            
            if password1 != password2:
                messages.error(request, 'Passwords do not match.')
                return redirect('staff:reset_password', uidb64=uidb64, token=token)

            # §32 A-07: shared password policy (minimum 8, no common).
            from django.contrib.auth.password_validation import validate_password
            from django.core.exceptions import ValidationError as DjangoValidationError
            try:
                validate_password(password1, user=user)
            except DjangoValidationError as exc:
                for error in exc.messages:
                    messages.error(request, error)
                return redirect('staff:reset_password', uidb64=uidb64, token=token)
            
            user.set_password(password1)
            user.save()
            
            messages.success(request, 'Your password has been reset successfully! You can now login.')
            return redirect('staff:login')
        
        return render(request, 'staff/reset_password.html', {'validlink': True})
    else:
        messages.error(request, 'Invalid or expired password reset link.')
        return redirect('staff:forgot_password')

def get_lgas_by_zone(request):
    zone_id = request.GET.get('zone_id')
    
    if not zone_id:
        return JsonResponse({'lgas': []})
    
    try:
        zone = Zone.objects.get(id=zone_id)
        lgas = LGA.objects.filter(zone=zone).values('id', 'name')
        return JsonResponse({'lgas': list(lgas)})
    except (Zone.DoesNotExist, ValueError, TypeError):
        return JsonResponse({'lgas': []})

def get_wards_by_lga(request):
    lga_id = request.GET.get('lga_id')
    
    if not lga_id:
        return JsonResponse({'wards': []})
    
    try:
        lga = LGA.objects.get(id=lga_id)
        wards = Ward.objects.filter(lga=lga).values('id', 'name')
        return JsonResponse({'wards': list(wards)})
    except (LGA.DoesNotExist, ValueError, TypeError):
        return JsonResponse({'wards': []})

def check_vacant_roles(request):
    from staff.services.vacancy import vacant_roles
    zone_id = request.GET.get('zone_id')
    lga_id = request.GET.get('lga_id')
    ward_id = request.GET.get('ward_id')
    try:
        zone = Zone.objects.get(id=zone_id) if zone_id else None
    except (Zone.DoesNotExist, ValueError, TypeError):
        zone = None
    try:
        lga = LGA.objects.get(id=lga_id) if lga_id else None
    except (LGA.DoesNotExist, ValueError, TypeError):
        lga = None
    try:
        ward = Ward.objects.get(id=ward_id) if ward_id else None
    except (Ward.DoesNotExist, ValueError, TypeError):
        ward = None
    return JsonResponse({'vacant_roles': vacant_roles(zone=zone, lga=lga, ward=ward)})

@strict_role_required('President')
@dashboard_access_required
def president_dashboard(request):
    from leadership.models import Zone
    from campaigns.models import Campaign
    from events.models import Event
    from donations.models import Donation, Expense
    from core.models import FAQ, CommunityReport
    from staff.models import WomensProgram, YouthProgram, WelfareProgram
    from django.db.models import Sum
    
    # Member statistics
    pending_approvals = User.objects.filter(status='PENDING').count()
    total_members = User.objects.filter(status='VERIFIED').count()
    # "Active Leaders" card: active = VERIFIED and is_active (§32 definition).
    total_leaders = User.objects.filter(status='VERIFIED', is_active=True).exclude(role='GENERAL').count()
    male_members = User.objects.filter(status='VERIFIED', gender='M').count()
    female_members = User.objects.filter(status='VERIFIED', gender='F').count()
    
    # Calculate member growth for this month
    now = timezone.now()
    first_day_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    member_growth_this_month = User.objects.filter(status='VERIFIED', created_at__gte=first_day_of_month).count()
    
    # Campaign statistics
    # Card is labelled "Published Articles": count published only.
    total_campaigns = Campaign.objects.filter(status='PUBLISHED').count()
    active_campaigns = Campaign.objects.filter(status='PUBLISHED').count()
    pending_campaigns = Campaign.objects.filter(status='PENDING').count()
    
    # Event statistics  
    upcoming_events = Event.objects.filter(start_date__gte=timezone.now()).count()
    total_events = Event.objects.count()
    
    # Financial statistics
    # Income rule (§32): verified plus recorded donations.
    total_donations = Donation.objects.filter(status__in=['VERIFIED', 'RECORDED']).aggregate(total=Sum('amount'))['total'] or 0
    pending_donations = Donation.objects.filter(status='UNVERIFIED').count()
    total_expenses = Expense.objects.aggregate(total=Sum('amount'))['total'] or 0
    
    # Disciplinary actions
    pending_disciplinary = DisciplinaryAction.objects.filter(status='PENDING').count()
    
    # Reporting statistics
    pending_reports = Report.objects.filter(is_reviewed=False).count()
    total_reports = Report.objects.count()
    
    # Organizational structure
    total_zones = Zone.objects.count()
    total_lgas = LGA.objects.count()
    total_wards = Ward.objects.count()
    
    # Programs statistics
    total_womens_programs = WomensProgram.objects.count()
    total_youth_programs = YouthProgram.objects.count()
    total_welfare_programs = WelfareProgram.objects.count()
    
    # Content
    total_faqs = FAQ.objects.count()
    
    pending_applicants = User.objects.filter(status='PENDING', is_superuser=False).order_by('-created_at')[:10]
    
    # Exact counts for five non-overlapping rolling seven-day windows.
    import json
    weeks_data = []
    membership_periods = []
    for i in range(4, -1, -1):
        start = now - timezone.timedelta(days=i*7 + 7)
        end = now - timezone.timedelta(days=i*7)
        count = User.objects.filter(status='VERIFIED', created_at__gte=start, created_at__lt=end).count()
        weeks_data.append(count)
        membership_periods.append({"label": "Past 7 days" if i == 0 else f"{i*7+7}–{i*7} days ago", "count": count})
    
    context = {
        'pending_approvals': pending_approvals,
        'total_members': total_members,
        'total_leaders': total_leaders,
        'male_members': male_members,
        'female_members': female_members,
        'member_growth_this_month': member_growth_this_month,
        'chart_data': json.dumps(weeks_data),
        'membership_periods': membership_periods,
        'total_campaigns': total_campaigns,
        'active_campaigns': active_campaigns,
        'pending_campaigns': pending_campaigns,
        'upcoming_events': upcoming_events,
        'total_events': total_events,
        'total_donations': total_donations,
        'pending_donations': pending_donations,
        'total_expenses': total_expenses,
        'pending_disciplinary': pending_disciplinary,
        'pending_reports': pending_reports,
        'total_reports': total_reports,
        'total_zones': total_zones,
        'total_lgas': total_lgas,
        'total_wards': total_wards,
        'total_womens_programs': total_womens_programs,
        'total_youth_programs': total_youth_programs,
        'total_welfare_programs': total_welfare_programs,
        'total_faqs': total_faqs,
        'pending_applicants': pending_applicants,
        'trusted_reporters_count': User.objects.filter(is_trusted_reporter=True).count(),
        'community_reports': CommunityReport.objects.all().order_by('-created_at')[:20],
        'community_reports_pending': CommunityReport.objects.filter(status='PENDING').count(),
        'recent_activities': [],
    }

    # Consistency Rounds C+D — member-distribution visuals. Additive
    # context only: every figure is an aggregate of the same member
    # register this dashboard already reports (counts only, no names).
    from core.coverage import coverage_rows, coverage_totals
    from core.dashboard_charts import bar_rows, count_by, donut_rows
    from intelligence.map_data import VIEWBOX as KEBBI_VIEWBOX
    verified_members = User.objects.filter(status='VERIFIED')
    _coverage = coverage_rows()
    context.update({
        'member_zone_bars': bar_rows(count_by(
            verified_members.filter(zone__isnull=False), 'zone__name')),
        'member_lga_bars': bar_rows(count_by(
            verified_members.filter(lga__isnull=False), 'lga__name')),
        'member_status_donut': donut_rows(count_by(
            User.objects.all(), 'status', User.STATUS_CHOICES)),
        'coverage_rows': _coverage,
        'coverage_totals': coverage_totals(_coverage),
        'map_viewbox': KEBBI_VIEWBOX,
        'selected_pk': None,
    })

    return render(request, 'staff/dashboards/president.html', context)

@strict_role_required('President')
def export_members_csv(request):
    import csv
    from django.http import HttpResponse
    
    members = User.objects.filter(status='VERIFIED', is_superuser=False).order_by('last_name', 'first_name')
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="kpn_all_members.csv"'
    
    from .models import MemberExportLog
    MemberExportLog.objects.create(user=request.user, format='csv', count=members.count(), filters='status=VERIFIED')

    writer = csv.writer(response)
    writer.writerow(['Name', 'Phone', 'Email', 'Gender', 'Role', 'Location', 'Date Joined'])
    
    for member in members:
        location = member.get_jurisdiction()
        writer.writerow([
            member.get_full_name(),
            member.phone,
            member.email,
            member.get_gender_display() if member.gender else '',
            member.get_role_display(),
            location,
            member.created_at.strftime('%Y-%m-%d')
        ])
    
    return response

@strict_role_required('President')
def export_members_pdf(request):
    from django.http import HttpResponse
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from io import BytesIO
    
    members = User.objects.filter(status='VERIFIED', is_superuser=False).order_by('last_name', 'first_name')

    from .models import MemberExportLog
    MemberExportLog.objects.create(user=request.user, format='pdf', count=members.count(), filters='status=VERIFIED')

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), topMargin=0.5*inch, bottomMargin=0.5*inch)
    
    elements = []
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=18,
        textColor=colors.HexColor('#28a745'),
        spaceAfter=30,
        alignment=1
    )
    
    title = Paragraph("KPN Members List", title_style)
    elements.append(title)
    elements.append(Spacer(1, 0.2*inch))
    
    data = [['Name', 'Phone', 'Email', 'Gender', 'Role', 'Location', 'Date Joined']]
    
    for member in members:
        location = member.get_jurisdiction()
        data.append([
            member.get_full_name(),
            member.phone,
            member.email or 'N/A',
            member.get_gender_display() if member.gender else 'N/A',
            member.get_role_display(),
            location,
            member.created_at.strftime('%Y-%m-%d')
        ])
    
    table = Table(data, repeatRows=1)
    
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#28a745')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.lightgrey]),
    ]))
    
    elements.append(table)
    
    doc.build(elements)
    
    buffer.seek(0)
    response = HttpResponse(buffer.read(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="kpn_all_members.pdf"'
    
    return response

@role_required('STATE', 'ZONAL', 'LGA')
def approve_members(request):
    from staff.services.member_admin import pending_applicants_qs
    pending_users = pending_applicants_qs(request.user)
    zone_filter = request.GET.get('zone') if request.user.role == 'STATE' else None
    lga_filter = request.GET.get('lga') if request.user.role == 'STATE' else None
    ward_filter = request.GET.get('ward') if request.user.role == 'STATE' else None
    if zone_filter: pending_users = pending_users.filter(zone_id=zone_filter)
    if lga_filter: pending_users = pending_users.filter(lga_id=lga_filter)
    if ward_filter: pending_users = pending_users.filter(ward_id=ward_filter)
    context = {'pending_users': pending_users,
        'zones': Zone.objects.all() if request.user.role == 'STATE' else None,
        'lgas': LGA.objects.all() if request.user.role == 'STATE' else None,
        'wards': Ward.objects.all() if request.user.role == 'STATE' else None,
        'zone_filter': zone_filter, 'lga_filter': lga_filter, 'ward_filter': ward_filter}
    return render(request, 'staff/approve_members.html', context)

@role_required('STATE', 'ZONAL', 'LGA')
def review_applicant(request, user_id):
    from staff.services.member_admin import pending_applicants_qs,decide_application,MemberDecisionError
    applicant = get_object_or_404(pending_applicants_qs(request.user), id=user_id)
    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            decided = decide_application(request.user, applicant.id, action, request.POST.get("reason", ""))
        except MemberDecisionError as exc:
            messages.error(request, exc.message)
            return redirect('staff:approve_members')
        if action == 'approve': messages.success(request, f'{decided.get_full_name()} has been approved.')
        else: messages.success(request, 'Application has been rejected and archived. Its records have been preserved.')
        return redirect('staff:approve_members')
    return render(request, 'staff/review_applicant.html', {'applicant': applicant})

@login_required
def manage_staff(request):
    # §32 Decision 3: the member directory is limited by the shared
    # leadership.access rules — state-wide only for the five named
    # titles, own area for senatorial/LGA/ward leaders, and no full
    # directory for other State officers (incl. the Media Director).
    from leadership.access import can_access_member_directory, directory_scope_qs
    if not can_access_member_directory(request.user):
        messages.error(request, 'You do not have permission to access the member directory.')
        return redirect('staff:dashboard')
    search = request.GET.get('search', '')
    role_filter = request.GET.get('role', '')
    zone_filter = request.GET.get('zone', '')
    status_filter = request.GET.get('status', '')

    # Exclude superusers from staff listings. §31 (owner, 1 Dec
    # 2026): rejected applicants and dismissed members are not staff —
    # they are hidden from this list unless a status filter names
    # them explicitly (the audit lookup stays possible).
    staff = User.objects.filter(is_superuser=False).order_by('-created_at')
    staff = directory_scope_qs(request.user, staff)
    if not status_filter:
        staff = staff.exclude(status__in=('REJECTED', 'DISMISSED'))

    if search:
        staff = staff.filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(username__icontains=search) |
            Q(email__icontains=search)
        )

    if role_filter:
        staff = staff.filter(role=role_filter)

    if zone_filter:
        staff = staff.filter(zone_id=zone_filter)

    if status_filter:
        staff = staff.filter(status=status_filter)

    zones = Zone.objects.all()

    # Decision 3: 25 people per page.
    from django.core.paginator import Paginator
    page_obj = Paginator(staff, 25).get_page(request.GET.get('page'))

    context = {
        'staff': page_obj,
        'page_obj': page_obj,
        'zones': zones,
        'search': search,
        'role_filter': role_filter,
        'zone_filter': zone_filter,
        'status_filter': status_filter,
    }

    return render(request, 'staff/manage_staff.html', context)

@approved_leader_required
def my_jurisdiction_members(request):
    """View all members in the leader's jurisdiction.

    §32 Decision 3: this list follows the shared directory rules —
    the five state-wide titles see all members, area leaders only
    their own area, and other State officers (incl. the Media
    Director) have no member directory here.
    """
    user = request.user
    from leadership.access import can_access_member_directory, directory_scope_qs, role_title, DIRECTORY_STATEWIDE_TITLES
    if not can_access_member_directory(user):
        messages.error(request, 'You do not have permission to access the member directory.')
        return redirect('staff:dashboard')

    search = request.GET.get('search', '')
    status_filter = request.GET.get('status', 'VERIFIED')

    # Base query - exclude superusers, scoped by the directory rules
    # (which also enforce the leader's jurisdiction).
    members = User.objects.filter(is_superuser=False).order_by('last_name', 'first_name')
    members = directory_scope_qs(user, members)

    if role_title(user) in DIRECTORY_STATEWIDE_TITLES:
        jurisdiction_name = "All Members"
    elif user.role == 'ZONAL' and user.zone:
        jurisdiction_name = f"{user.zone.name} Zone"
    elif user.role == 'LGA' and user.lga:
        jurisdiction_name = f"{user.lga.name} LGA"
    elif user.role == 'WARD' and user.ward:
        jurisdiction_name = f"{user.ward.name} Ward"
    else:
        jurisdiction_name = "All Members"

    # Apply filters
    if status_filter:
        members = members.filter(status=status_filter)

    if search:
        members = members.filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(username__icontains=search) |
            Q(email__icontains=search) |
            Q(phone__icontains=search)
        )

    total_count = members.count()
    from django.core.paginator import Paginator
    page_obj = Paginator(members, 25).get_page(request.GET.get('page'))

    context = {
        'members': page_obj,
        'page_obj': page_obj,
        'jurisdiction_name': jurisdiction_name,
        'total_count': total_count,
        'search': search,
        'status_filter': status_filter,
    }

    return render(request, 'staff/my_jurisdiction_members.html', context)

@approved_leader_required
def view_reports(request):
    """View reports submitted to the current user with dashboard statistics"""
    user = request.user
    
    filter_status = request.GET.get('status', 'all')
    
    is_president = user.role_definition and user.role_definition.title == 'President'
    is_state_supervisor = user.role_definition and user.role_definition.title == 'Director of Monitoring & Compliance'
    
    if is_president or is_state_supervisor:
        base_reports = Report.objects.all()
    else:
        base_reports = Report.objects.filter(submitted_to=user)
    
    reports = base_reports
    
    if filter_status == 'pending':
        reports = reports.filter(status='SUBMITTED', is_reviewed=False)
    elif filter_status == 'reviewed':
        reports = reports.filter(is_reviewed=True)
    elif filter_status == 'approved':
        reports = reports.filter(status='APPROVED')
    elif filter_status == 'flagged':
        reports = reports.filter(status='FLAGGED')
    elif filter_status == 'rejected':
        reports = reports.filter(status='REJECTED')
    elif filter_status == 'escalated':
        reports = reports.filter(status='ESCALATED')
    elif filter_status == 'overdue':
        from django.utils import timezone
        today = timezone.now().date()
        reports = reports.filter(
            deadline__lt=today,
            status__in=['DRAFT', 'SUBMITTED']
        )
    
    reports = reports.select_related('submitted_by', 'submitted_to', 'reviewed_by', 'parent_report').order_by('-created_at')
    
    pending_count = base_reports.filter(status='SUBMITTED', is_reviewed=False).count()
    reviewed_count = base_reports.filter(is_reviewed=True).count()
    approved_count = base_reports.filter(status='APPROVED').count()
    flagged_count = base_reports.filter(status='FLAGGED').count()
    rejected_count = base_reports.filter(status='REJECTED').count()
    escalated_count = base_reports.filter(status='ESCALATED').count()
    
    from django.utils import timezone
    today = timezone.now().date()
    overdue_count = base_reports.filter(
        deadline__lt=today,
        status__in=['DRAFT', 'SUBMITTED']
    ).count()
    
    context = {
        'reports': reports,
        'filter_status': filter_status,
        'pending_count': pending_count,
        'reviewed_count': reviewed_count,
        'approved_count': approved_count,
        'flagged_count': flagged_count,
        'rejected_count': rejected_count,
        'escalated_count': escalated_count,
        'overdue_count': overdue_count,
        'total_count': base_reports.count(),
    }
    
    return render(request, 'staff/view_reports.html', context)

@approved_leader_required
def disciplinary_actions(request):
    # §32 W-02 / Decision 2 + W-06: the case list is scoped by the
    # shared discipline service (President/VP/Legal see all but cases
    # about themselves; everyone else sees only cases they opened), so
    # a sub-state proposer lands on their own list after submitting.
    from .services.discipline import visible_cases
    actions = visible_cases(request.user)

    context = {
        'actions': actions,
    }

    return render(request, 'staff/disciplinary_actions.html', context)


@approved_leader_required
def create_disciplinary_action(request):
    # §32 W-02 / Decision 2: creation delegates to the shared discipline
    # service (also used by the API). Warnings are NOT auto-approved;
    # every case starts PENDING and needs a decision.
    from .forms import DisciplinaryActionForm
    from .services.discipline import DisciplineError, can_propose, propose_case

    if request.method == 'POST':
        form = DisciplinaryActionForm(request.POST, proposer=request.user)
        if form.is_valid():
            try:
                action = propose_case(
                    request.user, form.cleaned_data['user'],
                    form.cleaned_data['action_type'], form.cleaned_data['reason'])
            except DisciplineError as error:
                messages.error(request, error.message)
                return redirect('staff:disciplinary_actions')
            messages.success(
                request,
                f'{action.get_action_type_display()} proposed for '
                f'{action.user.get_full_name()}. Awaiting a decision.')
            return redirect('staff:disciplinary_actions')
        # A forged target is outside the service-filtered choices and
        # fails validation; surface the service's own message (for a
        # same-tier or upward target, the confidential-complaint
        # guidance) instead of a bare form error.
        target_id = request.POST.get('user')
        target = User.objects.filter(pk=target_id).first() if target_id else None
        if target is not None:
            check = can_propose(request.user, target)
            if not check.allowed:
                if check.code == 'confidential_complaint':
                    messages.warning(request, check.message)
                else:
                    messages.error(request, check.message)
                return redirect('staff:disciplinary_actions')
    else:
        form = DisciplinaryActionForm(proposer=request.user)

    context = {
        'form': form,
    }

    return render(request, 'staff/create_disciplinary_action.html', context)


def _disciplinary_decision_view(request, action_id, decision, template_name):
    """Shared web decision path (§32 W-02): both approve and reject
    delegate to staff.services.discipline.decide_case. Website
    administration (a superuser account) may act here when Decision 2
    makes it the decider of a President-proposed case, so the gate is
    verified-leader OR active superuser; the service decides who may
    actually decide."""
    action = get_object_or_404(
        DisciplinaryAction, pk=action_id, user__is_superuser=False)

    if request.method == 'POST':
        from .services.discipline import DisciplineError, decide_case
        reason = (request.POST.get('decision_reason')
                  or request.POST.get('reason') or '')
        try:
            decided = decide_case(request.user, action, decision, reason)
        except DisciplineError as error:
            messages.error(request, error.message)
            return redirect('staff:disciplinary_actions')
        member = decided.user
        if decision == 'approve':
            if decided.action_type == 'SUSPENSION':
                messages.success(request, f'{member.get_full_name()} has been suspended.')
            elif decided.action_type == 'DISMISSAL':
                messages.success(request, f'{member.get_full_name()} has been dismissed from the organization.')
            else:
                messages.success(request, f'{decided.get_action_type_display()} for {member.get_full_name()} has been approved.')
        else:
            messages.success(request, f'Disciplinary case for {member.get_full_name()} has been rejected. The record has been kept.')
        return redirect('staff:disciplinary_actions')

    context = {
        'action': action,
    }

    return render(request, template_name, context)


@login_required
def approve_disciplinary_action(request, action_id):
    if not (request.user.is_superuser
            or (request.user.status == 'VERIFIED' and request.user.is_leader())):
        messages.error(request, 'You do not have permission to approve disciplinary actions.')
        return redirect('staff:disciplinary_actions')
    return _disciplinary_decision_view(
        request, action_id, 'approve', 'staff/approve_disciplinary_action.html')


@login_required
def reject_disciplinary_action(request, action_id):
    if not (request.user.is_superuser
            or (request.user.status == 'VERIFIED' and request.user.is_leader())):
        messages.error(request, 'You do not have permission to reject disciplinary actions.')
        return redirect('staff:disciplinary_actions')
    return _disciplinary_decision_view(
        request, action_id, 'reject', 'staff/reject_disciplinary_action.html')

@specific_role_required('Director of Media & Communications')
@dashboard_access_required
def media_director_dashboard(request):
    from core.models import CommunityReport
    from campaigns.models import Campaign
    from media.models import MediaItem
    pending_campaigns = Campaign.objects.filter(status='PENDING').count()
    pending_media = MediaItem.objects.filter(status='PENDING').count()
    pending_members = User.objects.filter(status='PENDING').count()
    
    # Consistency Rounds C+D — community reports by status, aggregated
    # over the same report register this dashboard already lists.
    from core.dashboard_charts import bar_rows, count_by
    # §43: the Trackers section — tracker entry lives on this
    # dashboard, behind the same capability gates as the desks.
    from intelligence.models import Project
    from leadership.capabilities import capabilities_for
    from story_intelligence.models import Promise
    media_caps = capabilities_for(request.user)
    context = {
        'pending_campaigns': pending_campaigns,
        'pending_media': pending_media,
        'pending_members': pending_members,
        'trusted_reporters_count': User.objects.filter(is_trusted_reporter=True).count(),
        # §32 dashboard card: community reports still PENDING review.
        'pending_reports_count': CommunityReport.objects.filter(status='PENDING').count(),
        'community_reports': CommunityReport.objects.all().order_by('-created_at')[:30],
        'report_status_bars': bar_rows(count_by(
            CommunityReport.objects.all(), 'status',
            CommunityReport.STATUS_CHOICES)),
        'can_manage_promises': 'MANAGE_PROMISES' in media_caps,
        'can_manage_projects': 'MANAGE_PROJECTS' in media_caps,
        'promises_pending_review': Promise.objects.filter(
            public_display='PENDING_REVIEW').count(),
        'projects_pending_review': Project.objects.filter(
            public_display='PENDING_REVIEW').count(),
    }
    
    return render(request, 'staff/dashboards/media_director.html', context)

@specific_role_required('Director of Finance')
@dashboard_access_required
def treasurer_dashboard(request):
    from donations.models import Donation, Expense
    unverified_donations = Donation.objects.filter(status='UNVERIFIED').count()
    verified_donations = Donation.objects.filter(status='VERIFIED').count()

    # §32 dashboard cards (review source rule): income = verified plus
    # recorded donations; expenses = stored expense total; the
    # difference is a recorded balance over all records to date, not a
    # bank balance. Statewide — finance records carry no area field.
    total_income = Donation.objects.filter(
        status__in=['VERIFIED', 'RECORDED']).aggregate(
        total=Sum('amount'))['total'] or 0
    total_expenses = Expense.objects.aggregate(
        total=Sum('amount'))['total'] or 0

    context = {
        'unverified_donations': unverified_donations,
        'verified_donations': verified_donations,
        'total_income': total_income,
        'total_expenses': total_expenses,
        'balance': total_income - total_expenses,
    }
    
    return render(request, 'staff/dashboards/treasurer.html', context)

@specific_role_required('Finance Operations Officer')
@dashboard_access_required
def financial_secretary_dashboard(request):
    from donations.models import Donation, FinancialReport
    verified_donations = Donation.objects.filter(status='VERIFIED').count()
    financial_reports_count = FinancialReport.objects.count()
    
    context = {
        'verified_donations': verified_donations,
        'financial_reports_count': financial_reports_count,
    }
    
    return render(request, 'staff/dashboards/financial_secretary.html', context)

@specific_role_required('Director of Programmes & Events')
@dashboard_access_required
def organizing_secretary_dashboard(request):
    from events.models import MeetingMinutes, EventAttendance
    upcoming_events = Event.objects.filter(start_date__gte=timezone.now()).count()
    past_events = Event.objects.filter(start_date__lt=timezone.now()).count()

    context = {
        'upcoming_events': upcoming_events,
        'past_events': past_events,
        # §32 dashboard cards: all stored events (statewide authority)
        # and stored attendance records marked present.
        'events_count': Event.objects.count(),
        'attendance_count': EventAttendance.objects.filter(present=True).count(),
    }
    
    return render(request, 'staff/dashboards/organizing_secretary.html', context)

@specific_role_required('General Secretary')
@dashboard_access_required
def general_secretary_dashboard(request):
    from events.models import MeetingMinutes
    meeting_minutes_count = MeetingMinutes.objects.all().count()
    published_minutes = MeetingMinutes.objects.filter(is_published=True).count()
    upcoming_meetings = Event.objects.filter(start_date__gte=timezone.now()).count()
    
    context = {
        'meeting_minutes_count': meeting_minutes_count,
        'published_minutes': published_minutes,
        'upcoming_meetings': upcoming_meetings,
    }
    return render(request, 'staff/dashboards/general_secretary.html', context)

@specific_role_required('Senatorial Director')
@dashboard_access_required
def zonal_coordinator_dashboard(request):
    lgas_in_zone = LGA.objects.filter(zone=request.user.zone).count()
    members_in_zone = User.objects.filter(zone=request.user.zone, status='VERIFIED').count()
    
    # Get pending reports submitted to Senatorial Director
    pending_reports = Report.objects.filter(
        submitted_to=request.user,
        status='SUBMITTED'
    ).count()
    
    context = {
        'lgas_in_zone': lgas_in_zone,
        'members_in_zone': members_in_zone,
        'pending_reports': pending_reports,
    }
    
    return render(request, 'staff/dashboards/zonal_coordinator.html', context)

@specific_role_required('LGA Network Lead')
@dashboard_access_required
def lga_coordinator_dashboard(request):
    from core.models import CommunityReport
    wards_in_lga = Ward.objects.filter(lga=request.user.lga).count()
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count()

    # Get pending reports submitted to LGA Network Lead
    pending_reports = Report.objects.filter(
        submitted_to=request.user,
        status='SUBMITTED'
    ).count()

    community_reports = CommunityReport.objects.filter(lga=request.user.lga).order_by('-created_at')[:20] if request.user.lga else []

    # Round E (additive): status bars shaped from the same recent-20
    # community reports the page already lists — no new data access.
    from core.dashboard_charts import bar_rows
    status_counts = {}
    for report in community_reports:
        status_counts[report.status] = status_counts.get(report.status, 0) + 1
    community_report_status_bars = bar_rows([
        (label, status_counts.get(value, 0))
        for value, label in CommunityReport.STATUS_CHOICES
    ])

    # §33 (owner ruling, 2 Dec 2026): the D-05 sample workspace layout
    # fed by the Stage 4 queue context that used to be built here was
    # rejected by the owner; the dashboard renders its legacy template
    # again, which does not use those values, so they are no longer
    # computed.
    context = {
        'wards_in_lga': wards_in_lga,
        'members_in_lga': members_in_lga,
        'pending_reports': pending_reports,

        'community_reports': community_reports,
        'community_report_status_bars': community_report_status_bars,
    }

    return render(request, 'staff/dashboards/lga_coordinator.html', context)

@specific_role_required('Ward Community Lead')
@dashboard_access_required
def ward_coordinator_dashboard(request):
    from core.models import CommunityReport
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count()
    total_meetings = WardMeeting.objects.filter(ward=request.user.ward).count() if request.user.ward else 0
    reports_submitted = Report.objects.filter(submitted_by=request.user).count()

    community_reports = CommunityReport.objects.filter(ward=request.user.ward).order_by('-created_at')[:20] if request.user.ward else []

    # Round E (additive): status bars shaped from the same recent-20
    # community reports the page already lists — no new data access.
    from core.dashboard_charts import bar_rows
    status_counts = {}
    for report in community_reports:
        status_counts[report.status] = status_counts.get(report.status, 0) + 1
    community_report_status_bars = bar_rows([
        (label, status_counts.get(value, 0))
        for value, label in CommunityReport.STATUS_CHOICES
    ])

    context = {
        'members_in_ward': members_in_ward,
        'total_meetings': total_meetings,
        'reports_submitted': reports_submitted,

        'community_reports': community_reports,
        'community_report_status_bars': community_report_status_bars,
    }

    return render(request, 'staff/dashboards/ward_coordinator.html', context)

@specific_role_required('Vice President')
@dashboard_access_required
def vice_president_dashboard(request):
    """Vice President dashboard with inter-zone reports and disciplinary review"""
    from leadership.models import Zone
    
    # Get all zones with statistics
    zones = Zone.objects.all()
    zone_stats = []
    
    for zone in zones:
        # Exclude superusers from statistics
        total_members = User.objects.filter(zone=zone, status='VERIFIED', is_superuser=False).count()
        leaders = User.objects.filter(zone=zone, status='VERIFIED', is_superuser=False).exclude(role='GENERAL').count()
        lgas = zone.lgas.count()
        
        zone_stats.append({
            'zone': zone,
            'total_members': total_members,
            'leaders': leaders,
            'lgas': lgas,
        })
    
    # Get disciplinary actions for review (exclude actions against superusers)
    recent_disciplinary_actions = DisciplinaryAction.objects.filter(
        status='APPROVED',
        user__is_superuser=False
    ).order_by('-created_at')[:10]
    
    # Overall statistics - exclude superusers
    total_members = User.objects.filter(status='VERIFIED', is_superuser=False).count()
    total_leaders = User.objects.filter(status='VERIFIED', is_superuser=False).exclude(role='GENERAL').count()
    pending_members = User.objects.filter(status__in=['PENDING', 'UNDER_REVIEW'], is_superuser=False).count()
    
    # Round E (additive): bars shaped from the zone_stats rows the
    # page already tabulates — no new data access.
    from core.dashboard_charts import bar_rows
    zone_member_bars = bar_rows([
        (stat['zone'].name, stat['total_members']) for stat in zone_stats
    ])

    context = {
        'zone_stats': zone_stats,
        'recent_disciplinary_actions': recent_disciplinary_actions,
        'total_members': total_members,
        'total_leaders': total_leaders,
        'pending_members': pending_members,
        'zone_member_bars': zone_member_bars,
    }
    return render(request, 'staff/dashboards/vice_president.html', context)

@specific_role_required('Assistant General Secretary')
@dashboard_access_required
def assistant_general_secretary_dashboard(request):
    from core.models import FAQ
    
    # FAQ Statistics
    total_faqs = FAQ.objects.count()
    active_faqs = FAQ.objects.filter(is_active=True).count()
    inactive_faqs = FAQ.objects.filter(is_active=False).count()
    recent_faqs = FAQ.objects.all().order_by('-created_at')[:5]
    
    # §32 dashboard cards: minutes this officer recorded (drafts =
    # unpublished minutes), events those minutes document, and all
    # upcoming events (same definition as the General Secretary card).
    from events.models import MeetingMinutes
    context = {
        'total_faqs': total_faqs,
        'active_faqs': active_faqs,
        'inactive_faqs': inactive_faqs,
        'recent_faqs': recent_faqs,
        'minutes_drafted': MeetingMinutes.objects.filter(
            recorded_by=request.user, is_published=False).count(),
        'events_documented': MeetingMinutes.objects.filter(
            recorded_by=request.user).values('event').distinct().count(),
        'upcoming_meetings': Event.objects.filter(
            start_date__gte=timezone.now()).count(),
    }
    return render(request, 'staff/dashboards/assistant_general_secretary.html', context)

@specific_role_required('Director of Monitoring & Compliance')
@dashboard_access_required
def state_supervisor_dashboard(request):
    total_zones = Zone.objects.count()
    total_lgas = LGA.objects.count()
    
    # Get pending reports submitted to Director of Monitoring & Compliance
    pending_reports = Report.objects.filter(
        submitted_to=request.user,
        status='SUBMITTED'
    ).count()
    
    context = {
        'total_zones': total_zones,
        'total_lgas': total_lgas,
        'pending_reports': pending_reports,
        # §32 dashboard cards: "active" = VERIFIED status and is_active,
        # statewide (this officer's authority); pending reviews = stored
        # reports not yet reviewed, statewide.
        'total_active_members': User.objects.filter(
            status='VERIFIED', is_active=True).count(),
        'zones_count': total_zones,
        'pending_reviews': Report.objects.filter(is_reviewed=False).count(),
    }

    return render(request, 'staff/dashboards/state_supervisor.html', context)

@specific_role_required('Director of Legal Affairs & Ethics')
@dashboard_access_required
def legal_ethics_adviser_dashboard(request):
    disciplinary_actions = DisciplinaryAction.objects.all().count()
    pending_actions = DisciplinaryAction.objects.filter(status='PENDING').count()
    
    context = {
        'disciplinary_actions': disciplinary_actions,
        'pending_actions': pending_actions,
        # §32 dashboard cards: cases this adviser has legally reviewed,
        # and open (still pending) cases, excluding any case about the
        # adviser (Decision 2 visibility).
        'cases_reviewed': DisciplinaryAction.objects.filter(
            legal_reviewed_by=request.user).count(),
        'open_cases': DisciplinaryAction.objects.filter(
            status='PENDING').exclude(user=request.user).count(),
    }
    
    return render(request, 'staff/dashboards/legal_ethics_adviser.html', context)

@specific_role_required('Director of Community Engagement')
@dashboard_access_required
def director_of_mobilization_dashboard(request):
    total_members = User.objects.filter(status='VERIFIED').count()
    total_zones = Zone.objects.count()
    # §32 dashboard cards: new members = VERIFIED members whose
    # records were created this calendar month (same definition as the
    # President's member-growth card); pending = PENDING/UNDER_REVIEW.
    _month_start = timezone.now().replace(
        day=1, hour=0, minute=0, second=0, microsecond=0)
    context = {
        'total_members': total_members,
        'total_zones': total_zones,
        'new_members_this_month': User.objects.filter(
            status='VERIFIED', created_at__gte=_month_start).count(),
        'pending_members': User.objects.filter(
            status__in=['PENDING', 'UNDER_REVIEW']).count(),
    }
    
    return render(request, 'staff/dashboards/director_of_mobilization.html', context)

@specific_role_required('Assistant Director of Community Engagement')
@dashboard_access_required
def assistant_director_of_mobilization_dashboard(request):
    total_members = User.objects.filter(status='VERIFIED').count()
    # §32 dashboard cards: new members = VERIFIED members whose
    # records were created this calendar month (same definition as the
    # President's member-growth card); pending = PENDING/UNDER_REVIEW.
    _month_start = timezone.now().replace(
        day=1, hour=0, minute=0, second=0, microsecond=0)
    context = {
        'total_members': total_members,
        'new_members_this_month': User.objects.filter(
            status='VERIFIED', created_at__gte=_month_start).count(),
        'pending_members': User.objects.filter(
            status__in=['PENDING', 'UNDER_REVIEW']).count(),
    }
    
    return render(request, 'staff/dashboards/assistant_director_of_mobilization.html', context)

@specific_role_required('Assistant Director of Programmes & Events')
@dashboard_access_required
def assistant_organizing_secretary_dashboard(request):
    upcoming_events = Event.objects.filter(start_date__gte=timezone.now()).count()
    
    context = {
        'upcoming_events': upcoming_events,
    }
    
    return render(request, 'staff/dashboards/assistant_organizing_secretary.html', context)

@specific_role_required('Director of Audit & Accountability')
@dashboard_access_required
def auditor_general_dashboard(request):
    from donations.models import FinancialReport, AuditReport
    
    financial_reports = FinancialReport.objects.all()
    audit_reports = AuditReport.objects.filter(submitted_by=request.user)
    
    total_financial_reports = financial_reports.count()
    total_audit_reports = audit_reports.count()
    
    # Audit report status counts
    draft_audits = audit_reports.filter(status='DRAFT').count()
    submitted_audits = audit_reports.filter(status='SUBMITTED').count()
    reviewed_audits = audit_reports.filter(status='REVIEWED').count()
    
    context = {
        # §32 dashboard cards: all stored audit reports; pending =
        # submitted and not yet reviewed.
        'audits_count': AuditReport.objects.count(),
        'financial_reports_count': total_financial_reports,
        'pending_audits': AuditReport.objects.filter(status='SUBMITTED').count(),
        'total_financial_reports': total_financial_reports,
        'total_audit_reports': total_audit_reports,
        'financial_reports': financial_reports[:5],  # Latest 5 financial reports
        'audit_reports': audit_reports[:10],  # Latest 10 audit reports
        'draft_audits': draft_audits,
        'submitted_audits': submitted_audits,
        'reviewed_audits': reviewed_audits,
    }
    
    return render(request, 'staff/dashboards/auditor_general.html', context)

@specific_role_required('Director of Member Support & Welfare')
@dashboard_access_required
def welfare_officer_dashboard(request):
    from .models import WelfareProgram
    
    total_members = User.objects.filter(status='VERIFIED').count()
    
    # Get welfare programs based on user's jurisdiction
    if request.user.role == 'STATE':
        welfare_programs = WelfareProgram.objects.all()
    elif request.user.role == 'ZONAL' and request.user.zone:
        welfare_programs = WelfareProgram.objects.filter(zone=request.user.zone) | WelfareProgram.objects.filter(zone__isnull=True, lga__isnull=True)
    elif request.user.role == 'LGA' and request.user.lga:
        welfare_programs = WelfareProgram.objects.filter(lga=request.user.lga) | WelfareProgram.objects.filter(lga__isnull=True, zone=request.user.lga.zone)
    else:
        welfare_programs = WelfareProgram.objects.none()
    
    # Program statistics
    ongoing_programs = welfare_programs.filter(status='ONGOING').count()
    planned_programs = welfare_programs.filter(status='PLANNED').count()
    completed_programs = welfare_programs.filter(status='COMPLETED').count()
    total_beneficiaries = sum([p.get_beneficiary_count() for p in welfare_programs])
    
    context = {
        'total_members': total_members,
        'welfare_programs': welfare_programs[:10],  # Latest 10 programs
        'ongoing_programs': ongoing_programs,
        'planned_programs': planned_programs,
        'completed_programs': completed_programs,
        'total_beneficiaries': total_beneficiaries,
    }
    
    return render(request, 'staff/dashboards/welfare_officer.html', context)

@specific_role_required('Director of Youth Development')
@dashboard_access_required
def youth_empowerment_officer_dashboard(request):
    from .models import YouthProgram
    
    total_members = User.objects.filter(status='VERIFIED').count()
    
    # Get youth programs based on user's jurisdiction
    if request.user.role == 'STATE':
        youth_programs = YouthProgram.objects.all()
    elif request.user.role == 'ZONAL' and request.user.zone:
        youth_programs = YouthProgram.objects.filter(zone=request.user.zone) | YouthProgram.objects.filter(zone__isnull=True, lga__isnull=True)
    elif request.user.role == 'LGA' and request.user.lga:
        youth_programs = YouthProgram.objects.filter(lga=request.user.lga) | YouthProgram.objects.filter(lga__isnull=True, zone=request.user.lga.zone)
    else:
        youth_programs = YouthProgram.objects.none()
    
    # Program statistics
    ongoing_programs = youth_programs.filter(status='ONGOING').count()
    planned_programs = youth_programs.filter(status='PLANNED').count()
    completed_programs = youth_programs.filter(status='COMPLETED').count()
    total_participants = sum([p.get_participant_count() for p in youth_programs])
    
    # §32 dashboard cards: opportunities currently listed on the hub
    # (OPEN/CLOSING_SOON); youth enrolled = distinct stored YouthProgram
    # participants within this officer's programme scope; active
    # programmes = ONGOING programmes in the same scope.
    from core.models import Opportunity
    context = {
        'opportunities_count': Opportunity.objects.filter(
            status__in=['OPEN', 'CLOSING_SOON']).count(),
        'youth_enrolled': User.objects.filter(
            youth_programs__in=youth_programs).distinct().count(),
        'active_programs': youth_programs.filter(status='ONGOING').count(),
        'total_members': total_members,
        'youth_programs': youth_programs[:10],  # Latest 10 programs
        'ongoing_programs': ongoing_programs,
        'planned_programs': planned_programs,
        'completed_programs': completed_programs,
        'total_participants': total_participants,
    }
    
    return render(request, 'staff/dashboards/youth_empowerment_officer.html', context)

@specific_role_required("Director of Women's Development")
@dashboard_access_required
def women_leader_dashboard(request):
    # Filter only female members
    if request.user.role == 'STATE':
        female_members = User.objects.filter(status='VERIFIED', gender='F')
    elif request.user.role == 'ZONAL':
        female_members = User.objects.filter(status='VERIFIED', gender='F', zone=request.user.zone)
    elif request.user.role == 'LGA':
        female_members = User.objects.filter(status='VERIFIED', gender='F', lga=request.user.lga)
    else:
        female_members = User.objects.none()
    
    total_members = female_members.count()
    
    # Get role-based statistics for female members
    state_female_count = female_members.filter(role='STATE').count()
    zonal_female_count = female_members.filter(role='ZONAL').count()
    lga_female_count = female_members.filter(role='LGA').count()
    ward_female_count = female_members.filter(role='WARD').count()
    general_female_count = female_members.filter(role='GENERAL').count()
    
    # §32 dashboard cards: women members = VERIFIED, active, female
    # members in scope; empowerment events = stored Women's Programmes
    # of type EMPOWERMENT in the same scope.
    _womens_scope = WomensProgram.objects.all()
    if request.user.lga:
        _womens_scope = _womens_scope.filter(lga=request.user.lga)
    elif request.user.zone:
        _womens_scope = _womens_scope.filter(zone=request.user.zone)
    context = {
        'women_members_count': female_members.filter(is_active=True).count(),
        'empowerment_events': _womens_scope.filter(
            program_type='EMPOWERMENT').count(),
        'total_members': total_members,
        'female_members': female_members[:20],  # Show first 20
        'state_female_count': state_female_count,
        'zonal_female_count': zonal_female_count,
        'lga_female_count': lga_female_count,
        'ward_female_count': ward_female_count,
        'general_female_count': general_female_count,
    }
    
    return render(request, 'staff/dashboards/women_leader.html', context)

@specific_role_required("Assistant Director of Women's Development")
@dashboard_access_required
def assistant_women_leader_dashboard(request):
    # Filter only female members
    if request.user.role == 'STATE':
        female_members = User.objects.filter(status='VERIFIED', gender='F')
    elif request.user.role == 'ZONAL':
        female_members = User.objects.filter(status='VERIFIED', gender='F', zone=request.user.zone)
    elif request.user.role == 'LGA':
        female_members = User.objects.filter(status='VERIFIED', gender='F', lga=request.user.lga)
    else:
        female_members = User.objects.none()
    
    total_members = female_members.count()

    # §32 dashboard cards: as on the Women's Director dashboard;
    # events supported = stored Women's Programmes in scope.
    _womens_scope = WomensProgram.objects.all()
    if request.user.lga:
        _womens_scope = _womens_scope.filter(lga=request.user.lga)
    elif request.user.zone:
        _womens_scope = _womens_scope.filter(zone=request.user.zone)
    context = {
        'women_members_count': female_members.filter(is_active=True).count(),
        'events_supported': _womens_scope.count(),
        'total_members': total_members,
        'female_members': female_members[:20],  # Show first 20
    }

    return render(request, 'staff/dashboards/assistant_women_leader.html', context)

@specific_role_required('Assistant Director of Media & Communications')
@dashboard_access_required
def assistant_media_director_dashboard(request):
    pending_campaigns = Campaign.objects.filter(status='PENDING').count()
    pending_media = MediaItem.objects.filter(status='PENDING').count()

    context = {
        'pending_campaigns': pending_campaigns,
        'pending_media': pending_media,
        # §32 dashboard cards, filtered by this officer as author:
        # internal reports submitted, stories published, stories
        # pending review.
        'reports_submitted': Report.objects.filter(submitted_by=request.user).count(),
        'published_stories': Campaign.objects.filter(
            author=request.user, status='PUBLISHED').count(),
        'pending_review': Campaign.objects.filter(
            author=request.user, status='PENDING').count(),
    }
    
    return render(request, 'staff/dashboards/assistant_media_director.html', context)

@specific_role_required('Director of Public Relations & Partnerships')
@dashboard_access_required
def pr_officer_dashboard(request):
    published_campaigns = Campaign.objects.filter(status='PUBLISHED').count()
    total_outreach = CommunityOutreach.objects.count()
    completed_outreach = CommunityOutreach.objects.filter(status='COMPLETED').count()

    # §32 dashboard card: active campaigns = stored AdvocacyCampaign
    # records with lifecycle status ACTIVE and shown publicly.
    from core.models import AdvocacyCampaign
    context = {
        'published_campaigns': published_campaigns,
        'total_outreach': total_outreach,
        'completed_outreach': completed_outreach,
        'active_campaigns': AdvocacyCampaign.objects.filter(
            status='ACTIVE', is_active=True).count(),
    }
    
    return render(request, 'staff/dashboards/pr_officer.html', context)

@specific_role_required('Senatorial Administrative Officer')
@dashboard_access_required
def zonal_secretary_dashboard(request):
    lgas_in_zone = LGA.objects.filter(zone=request.user.zone).count() if request.user.zone else 0
    members_in_zone = User.objects.filter(zone=request.user.zone, status='VERIFIED').count() if request.user.zone else 0
    
    context = {
        'lgas_in_zone': lgas_in_zone,
        'members_in_zone': members_in_zone,
        # §32 dashboard card: stored internal reports submitted by
        # members of this officer's zone.
        'reports_documented': Report.objects.filter(
            submitted_by__zone=request.user.zone).count() if request.user.zone else 0,
    }

    return render(request, 'staff/dashboards/zonal_secretary.html', context)

@specific_role_required('Senatorial Communications Officer')
@dashboard_access_required
def zonal_publicity_officer_dashboard(request):
    members_in_zone = User.objects.filter(zone=request.user.zone, status='VERIFIED').count() if request.user.zone else 0

    context = {
        'members_in_zone': members_in_zone,
        'lgas_in_zone': LGA.objects.filter(zone=request.user.zone).count() if request.user.zone else 0,
        # §32 dashboard card: announcements this officer created.
        'announcements': Announcement.objects.filter(created_by=request.user).count(),
    }
    
    return render(request, 'staff/dashboards/zonal_publicity_officer.html', context)

@specific_role_required('LGA Administrative Officer')
@dashboard_access_required
def lga_secretary_dashboard(request):
    wards_in_lga = Ward.objects.filter(lga=request.user.lga).count() if request.user.lga else 0
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'wards_in_lga': wards_in_lga,
        'members_in_lga': members_in_lga,
        # §32 dashboard card: stored internal reports submitted by
        # members of this officer's LGA.
        'reports_documented': Report.objects.filter(
            submitted_by__lga=request.user.lga).count() if request.user.lga else 0,
    }

    return render(request, 'staff/dashboards/lga_secretary.html', context)

@specific_role_required('LGA Programmes Officer')
@dashboard_access_required
def lga_organizing_secretary_dashboard(request):
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'members_in_lga': members_in_lga,
    }
    
    return render(request, 'staff/dashboards/lga_organizing_secretary.html', context)

@specific_role_required('LGA Finance Officer')
@dashboard_access_required
def lga_treasurer_dashboard(request):
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'members_in_lga': members_in_lga,
    }
    
    return render(request, 'staff/dashboards/lga_treasurer.html', context)

@specific_role_required('LGA Communications Officer')
@dashboard_access_required
def lga_publicity_officer_dashboard(request):
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'members_in_lga': members_in_lga,
    }
    
    context['announcements'] = Announcement.objects.filter(created_by=request.user).count()
    return render(request, 'staff/dashboards/lga_publicity_officer.html', context)

@specific_role_required('LGA Monitoring Officer')
@dashboard_access_required
def lga_supervisor_dashboard(request):
    wards_in_lga = Ward.objects.filter(lga=request.user.lga).count() if request.user.lga else 0
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0

    context = {
        'wards_in_lga': wards_in_lga,
        'members_in_lga': members_in_lga,
    }
    
    return render(request, 'staff/dashboards/lga_supervisor.html', context)

@specific_role_required("LGA Women's Development Officer")
@dashboard_access_required
def lga_women_leader_dashboard(request):
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'members_in_lga': members_in_lga,
    }
    
    # §32 dashboard card: women members = VERIFIED, active, female
    # members in this officer's LGA.
    context['women_count'] = User.objects.filter(
        lga=request.user.lga, status='VERIFIED', is_active=True,
        gender='F').count() if request.user.lga else 0
    return render(request, 'staff/dashboards/lga_women_leader.html', context)

@specific_role_required('LGA Member Support Officer')
@dashboard_access_required
def lga_welfare_officer_dashboard(request):
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'members_in_lga': members_in_lga,
    }
    
    return render(request, 'staff/dashboards/lga_welfare_officer.html', context)

@specific_role_required('LGA Community Engagement Officer')
@dashboard_access_required
def lga_contact_mobilization_dashboard(request):
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'members_in_lga': members_in_lga,
    }
    
    # §32 dashboard card: VERIFIED members in this LGA whose records
    # were created this calendar month.
    _month_start = timezone.now().replace(
        day=1, hour=0, minute=0, second=0, microsecond=0)
    context['new_members'] = User.objects.filter(
        lga=request.user.lga, status='VERIFIED',
        created_at__gte=_month_start).count() if request.user.lga else 0
    return render(request, 'staff/dashboards/lga_contact_mobilization.html', context)

@specific_role_required('LGA Adviser')
@dashboard_access_required
def lga_adviser_dashboard(request):
    members_in_lga = User.objects.filter(lga=request.user.lga, status='VERIFIED').count() if request.user.lga else 0
    
    context = {
        'members_in_lga': members_in_lga,
    }
    
    return render(request, 'staff/dashboards/lga_adviser.html', context)

@specific_role_required('Ward Administrative Officer')
@dashboard_access_required
def ward_secretary_dashboard(request):
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count() if request.user.ward else 0
    total_meetings = WardMeeting.objects.filter(ward=request.user.ward).count() if request.user.ward else 0
    
    context = {
        'members_in_ward': members_in_ward,
        'total_meetings': total_meetings,
        # §32 dashboard card: ward meetings in this ward with minutes
        # recorded (non-empty minutes text).
        'meetings_documented': WardMeeting.objects.filter(
            ward=request.user.ward).exclude(minutes='').count() if request.user.ward else 0,
    }

    return render(request, 'staff/dashboards/ward_secretary.html', context)

@specific_role_required('Ward Programmes Officer')
@dashboard_access_required
def ward_organizing_secretary_dashboard(request):
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count() if request.user.ward else 0
    
    context = {
        'members_in_ward': members_in_ward,
    }
    
    return render(request, 'staff/dashboards/ward_organizing_secretary.html', context)

@specific_role_required('Ward Finance Officer')
@dashboard_access_required
def ward_treasurer_dashboard(request):
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count() if request.user.ward else 0
    
    context = {
        'members_in_ward': members_in_ward,
    }
    
    return render(request, 'staff/dashboards/ward_treasurer.html', context)

@specific_role_required('Ward Communications Officer')
@dashboard_access_required
def ward_publicity_officer_dashboard(request):
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count() if request.user.ward else 0
    
    context = {
        'members_in_ward': members_in_ward,
    }
    
    context['announcements'] = Announcement.objects.filter(created_by=request.user).count()
    return render(request, 'staff/dashboards/ward_publicity_officer.html', context)

@specific_role_required('Ward Community Support Officer')
@dashboard_access_required
def ward_financial_secretary_dashboard(request):
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count() if request.user.ward else 0
    
    context = {
        'members_in_ward': members_in_ward,
    }
    
    return render(request, 'staff/dashboards/ward_financial_secretary.html', context)

@specific_role_required('Ward Monitoring Officer')
@dashboard_access_required
def ward_supervisor_dashboard(request):
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count() if request.user.ward else 0
    
    context = {
        'members_in_ward': members_in_ward,
    }
    
    return render(request, 'staff/dashboards/ward_supervisor.html', context)

@specific_role_required('Ward Adviser')
@dashboard_access_required
def ward_adviser_dashboard(request):
    members_in_ward = User.objects.filter(ward=request.user.ward, status='VERIFIED').count() if request.user.ward else 0
    
    context = {
        'members_in_ward': members_in_ward,
    }
    
    return render(request, 'staff/dashboards/ward_adviser.html', context)


@strict_role_required('President')
def edit_member_role(request, user_id):
    from .forms import EditMemberRoleForm
    
    member = get_object_or_404(
        User.objects.filter(is_superuser=False), pk=user_id)
    
    if request.method == 'POST':
        form = EditMemberRoleForm(request.POST, instance=member)
        if form.is_valid():
            from staff.services.assignments import assign_member
            from django.core.exceptions import ValidationError
            data=form.cleaned_data
            try:
                updated_member=assign_member(member.pk,data.get('role_definition'),data.get('zone'),data.get('lga'),data.get('ward'))
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
                return redirect('staff:edit_member_role', user_id=user_id)
            messages.success(request, f'Successfully updated {updated_member.get_full_name()}\'s role.')
            return redirect('staff:manage_staff')
    else:
        form = EditMemberRoleForm(instance=member)
    
    context = {
        'form': form,
        'member': member,
    }
    return render(request, 'staff/edit_member_role.html', context)


@strict_role_required('President')
def promote_member(request, user_id):
    from .forms import PromoteMemberForm
    
    member = get_object_or_404(
        User.objects.filter(is_superuser=False), pk=user_id)
    
    if request.method == 'POST':
        form = PromoteMemberForm(request.POST, user=member)
        if form.is_valid():
            new_role_def = form.cleaned_data['new_role_definition']
            zone = form.cleaned_data.get('zone')
            lga = form.cleaned_data.get('lga')
            ward = form.cleaned_data.get('ward')
            
            from staff.services.assignments import assign_member
            from django.core.exceptions import ValidationError
            try:
                member=assign_member(member.pk,new_role_def,zone,lga,ward)
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
                return redirect('staff:promote_member', user_id=user_id)

            messages.success(request, f'Successfully promoted {member.get_full_name()} to {new_role_def.title}.')
            return redirect('staff:manage_staff')
    else:
        form = PromoteMemberForm(user=member)
    
    context = {
        'form': form,
        'member': member,
    }
    return render(request, 'staff/promote_member.html', context)


@strict_role_required('President')
def demote_member(request, user_id):
    from .forms import DemoteMemberForm
    
    member = get_object_or_404(
        User.objects.filter(is_superuser=False), pk=user_id)
    
    if request.method == 'POST':
        form = DemoteMemberForm(request.POST, user=member)
        if form.is_valid():
            new_role = form.cleaned_data['new_role']
            
            from staff.services.assignments import assign_member
            from django.core.exceptions import ValidationError
            data=form.cleaned_data
            definition=None if new_role=='GENERAL' else data.get('new_role_definition')
            if new_role!='GENERAL' and not definition:
                messages.error(request, 'Please select a specific position.')
                return redirect('staff:demote_member', user_id=user_id)
            try:
                member=assign_member(member.pk,definition,data.get('zone'),data.get('lga'),data.get('ward'))
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
                return redirect('staff:demote_member', user_id=user_id)
            messages.success(request, f"Successfully changed {member.get_full_name()}'s position.")

            return redirect('staff:manage_staff')
    else:
        form = DemoteMemberForm(user=member)
    
    context = {
        'form': form,
        'member': member,
    }
    return render(request, 'staff/demote_member.html', context)


@strict_role_required('President')
def dismiss_member(request, user_id):
    member = get_object_or_404(
        User.objects.filter(is_superuser=False), pk=user_id)

    if request.method == 'POST':
        reason = request.POST.get('reason', '')
        # §31: dismissal is terminal (DISMISSED + inactive), not a
        # suspension — the member leaves every member list and can no
        # longer sign in. The record is kept for audit.
        member.status = 'DISMISSED'
        member.is_active = False
        member.save(update_fields=['status', 'is_active'])
        
        messages.success(request, f'{member.get_full_name()} has been dismissed from the organization.')
        return redirect('staff:manage_staff')
    
    context = {
        'member': member,
    }
    return render(request, 'staff/dismiss_member.html', context)


@strict_role_required('President')
def suspend_member(request, user_id):
    member = get_object_or_404(
        User.objects.filter(is_superuser=False), pk=user_id)
    
    if request.method == 'POST':
        reason = request.POST.get('reason', '')
        member.status = 'SUSPENDED'
        member.save()
        
        messages.success(request, f'{member.get_full_name()} has been suspended.')
        return redirect('staff:manage_staff')
    
    context = {
        'member': member,
    }
    return render(request, 'staff/suspend_member.html', context)


@strict_role_required('President')
def reinstate_member(request, user_id):
    member = get_object_or_404(
        User.objects.filter(is_superuser=False), pk=user_id)
    
    if request.method == 'POST':
        from staff.services.assignments import assign_member
        from django.core.exceptions import ValidationError
        if member.archived_at:
            messages.error(request, 'Archived applications cannot be reinstated as approved members. Review the application separately.')
            return redirect('staff:manage_staff')
        if member.status == 'DISMISSED':
            # §31: dismissal is terminal — a dismissed member is not
            # brought back through reinstatement.
            messages.error(request, 'Dismissed members cannot be reinstated.')
            return redirect('staff:manage_staff')
        try:
            member=assign_member(member.pk,member.role_definition,member.zone,member.lga,member.ward,verified=True,approver=request.user)
        except ValidationError as exc:
            messages.error(request, '; '.join(exc.messages))
            return redirect('staff:manage_staff')

        messages.success(request, f'{member.get_full_name()} has been reinstated.')
        return redirect('staff:manage_staff')
    
    context = {
        'member': member,
    }
    return render(request, 'staff/reinstate_member.html', context)


@strict_role_required('President')
def swap_positions(request):
    from .forms import SwapPositionsForm
    
    if request.method == 'POST':
        form = SwapPositionsForm(request.POST)
        if form.is_valid():
            member1 = form.cleaned_data['member1']
            member2 = form.cleaned_data['member2']
            
            from staff.services.assignments import swap_members
            from django.core.exceptions import ValidationError
            try:
                member1,member2=swap_members(member1.pk,member2.pk)
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
                return redirect('staff:swap_positions')

            messages.success(request, f'Successfully swapped positions between {member1.get_full_name()} and {member2.get_full_name()}.')
            return redirect('staff:manage_staff')
    else:
        form = SwapPositionsForm()
    
    context = {
        'form': form,
    }
    return render(request, 'staff/swap_positions.html', context)




@specific_role_required('Director of Women Development', 'Assistant Director of Women Development')
def women_members(request):
    """Female members dashboard for Women Leader"""
    search = request.GET.get('search', '')
    zone_filter = request.GET.get('zone', '')
    lga_filter = request.GET.get('lga', '')
    
    female_members = User.objects.filter(status='VERIFIED', gender='F').order_by('last_name', 'first_name')
    
    if search:
        female_members = female_members.filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(username__icontains=search)
        )
    
    if zone_filter:
        female_members = female_members.filter(zone_id=zone_filter)
    
    if lga_filter:
        female_members = female_members.filter(lga_id=lga_filter)
    
    zones = Zone.objects.all()
    lgas = LGA.objects.all()
    
    context = {
        'female_members': female_members,
        'total_count': female_members.count(),
        'zones': zones,
        'lgas': lgas,
        'zone_filter': zone_filter,
        'lga_filter': lga_filter,
        'search': search,
    }
    return render(request, 'staff/women_members.html', context)


@strict_role_required('Director of Membership & Mobilization', 'Assistant Director of Membership & Mobilization', 'LGA Community Engagement Officer', 'President', 'Senatorial Director', 'LGA Network Lead', 'Ward Community Lead')
def member_mobilization(request):
    """Member filtering and contact list generation for mobilization"""
    import csv
    from django.http import HttpResponse
    
    form = MemberMobilizationFilterForm(request.GET or None)
    # §32 Decision 3: start from the shared member list — jurisdiction
    # scoping and the §31 REJECTED/DISMISSED exclusions come from
    # member_admin.members_qs, never a raw all-members query.
    from staff.services.member_admin import members_qs
    members = members_qs(request.user)
    
    # Apply filters
    if form.is_valid():
        if form.cleaned_data.get('zone'):
            members = members.filter(zone=form.cleaned_data['zone'])
        
        if form.cleaned_data.get('lga'):
            members = members.filter(lga=form.cleaned_data['lga'])
        
        if form.cleaned_data.get('ward'):
            members = members.filter(ward=form.cleaned_data['ward'])
        
        if form.cleaned_data.get('role'):
            members = members.filter(role=form.cleaned_data['role'])
        
        if form.cleaned_data.get('tier'):
            members = members.filter(role=form.cleaned_data['tier'])
        
        if form.cleaned_data.get('gender'):
            members = members.filter(gender=form.cleaned_data['gender'])
        
        if form.cleaned_data.get('status'):
            members = members.filter(status=form.cleaned_data['status'])
        else:
            # If no status filter selected, default to APPROVED members only
            members = members.filter(status='VERIFIED')
    
    # §32 Decision 3: exports are President-only and logged, on every
    # surface — including this mobilisation screen.
    if 'export' in request.GET:
        from leadership.access import can_export_members
        if not can_export_members(request.user):
            messages.error(request, 'Only the President may export member lists.')
            return redirect('staff:member_mobilization')
        from .models import MemberExportLog
        MemberExportLog.objects.create(
            user=request.user, format=request.GET.get('export', ''),
            count=members.count(), filters=str(dict(request.GET)))

    # Handle CSV export
    if 'export' in request.GET and request.GET['export'] == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="kpn_contact_list.csv"'
        
        writer = csv.writer(response)
        writer.writerow(['Name', 'Phone', 'Role', 'Zone', 'LGA', 'Ward', 'Gender', 'Status'])
        
        for member in members:
            writer.writerow([
                member.get_full_name(),
                member.phone,
                member.get_role_display(),
                member.zone.name if member.zone else '',
                member.lga.name if member.lga else '',
                member.ward.name if member.ward else '',
                member.get_gender_display() if member.gender else '',
                member.get_status_display()
            ])
        
        return response
    
    # Handle PDF export
    if 'export' in request.GET and request.GET['export'] == 'pdf':
        from reportlab.lib.pagesizes import letter, landscape
        from reportlab.lib import colors
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_LEFT, TA_RIGHT
        from io import BytesIO
        from datetime import datetime
        
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=30, leftMargin=30, topMargin=70, bottomMargin=50)
        elements = []
        styles = getSampleStyleSheet()
        
        # Letterhead Header Styles
        header_style = ParagraphStyle(
            'HeaderStyle',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.black,
            spaceAfter=2,
            alignment=TA_LEFT
        )
        
        header_right_style = ParagraphStyle(
            'HeaderRightStyle',
            parent=styles['Normal'],
            fontSize=9,
            textColor=colors.black,
            spaceAfter=2,
            alignment=TA_RIGHT
        )
        
        footer_style = ParagraphStyle(
            'FooterStyle',
            parent=styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#333333'),
            spaceAfter=4,
            alignment=TA_LEFT
        )
        
        # Add letterhead header
        header_data = [
            [Paragraph("Our Ref:", header_style), '', Paragraph(f"Date: {datetime.now().strftime('%B %d, %Y')}", header_right_style)]
        ]
        header_table = Table(header_data, colWidths=[2*inch, 4*inch, 3*inch])
        header_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('ALIGN', (2, 0), (2, 0), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        elements.append(header_table)
        elements.append(Spacer(1, 0.3*inch))
        
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=14,
            textColor=colors.HexColor('#28a745'),
            spaceAfter=10,
            alignment=1
        )
        
        title = Paragraph("MEMBER CONTACT LIST", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.2*inch))
        
        data = [['Name', 'Phone', 'Role', 'Zone', 'LGA', 'Ward', 'Gender', 'Status']]
        
        for member in members:
            data.append([
                member.get_full_name(),
                member.phone or '',
                member.get_role_display(),
                member.zone.name if member.zone else '',
                member.lga.name if member.lga else '',
                member.ward.name if member.ward else '',
                member.get_gender_display() if member.gender else '',
                member.get_status_display()
            ])
        
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#28a745')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 8),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f0f0f0')]),
        ]))
        
        elements.append(table)
        elements.append(Spacer(1, 0.3*inch))
        
        # Add letterhead footer
        footer_text = Paragraph(
            '<b>info@kpn.com.ng</b><br/>'
            'Sani Abacha Bypass Road, Birnin Kebbi &nbsp;&nbsp;&nbsp; '
            '+2348037851112<br/>'
            '<b>www.mykpn.onrender.com</b>',
            footer_style
        )
        elements.append(footer_text)
        
        doc.build(elements)
        
        buffer.seek(0)
        response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="kpn_contact_list.pdf"'
        
        return response
    
    # Pagination
    from django.core.paginator import Paginator
    paginator = Paginator(members, 25)  # Decision 3: 25 members per page
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'form': form,
        'members': page_obj,
        'total_count': members.count(),
    }
    
    return render(request, 'staff/member_mobilization.html', context)



def _scoped_programmes(model, user):
    """§32 W-05: the one area scope for programme records on the web —
    mirrors rest_api.workflow_views.scoped_programs. STATE sees all,
    ZONAL its zone (plus state-wide), LGA its LGA (plus zonal/state-wide
    for its zone), every other tier none (no ward field exists)."""
    if user.role == 'STATE':
        return model.objects.all()
    if user.role == 'ZONAL' and user.zone_id:
        return model.objects.filter(models.Q(zone_id=user.zone_id) | models.Q(zone__isnull=True, lga__isnull=True))
    if user.role == 'LGA' and user.lga_id:
        return model.objects.filter(models.Q(lga_id=user.lga_id) | models.Q(zone_id=user.lga.zone_id, lga__isnull=True) | models.Q(zone__isnull=True, lga__isnull=True))
    return model.objects.none()


def _set_programme_jurisdiction(program, user):
    if user.role == 'ZONAL':
        program.zone = user.zone
    elif user.role == 'LGA':
        program.lga = user.lga
        program.zone = user.lga.zone if user.lga else user.zone


# Women's Program Management Views

@strict_role_required('Director of Women\'s Development', 'Assistant Director of Women\'s Development', 'LGA Women\'s Development Officer')
def womens_programs_list(request):
    """List all women's programs"""
    user = request.user
    
    # Filter programs based on user's jurisdiction
    if user.role == 'STATE':
        programs = WomensProgram.objects.all()
    elif user.role == 'ZONAL':
        programs = WomensProgram.objects.filter(
            models.Q(zone=user.zone) | models.Q(zone__isnull=True, lga__isnull=True)
        )
    elif user.role == 'LGA':
        programs = WomensProgram.objects.filter(
            models.Q(lga=user.lga) | models.Q(zone=user.zone, lga__isnull=True) | models.Q(zone__isnull=True, lga__isnull=True)
        )
    else:
        programs = WomensProgram.objects.none()
    
    programs = programs.order_by('-created_at')
    
    context = {
        'programs': programs,
    }
    return render(request, 'staff/womens_programs/list.html', context)


@strict_role_required('Director of Women\'s Development', 'Assistant Director of Women\'s Development', 'LGA Women\'s Development Officer')
def create_womens_program(request):
    """Create a new women's program"""
    from .forms import WomensProgramForm
    
    if request.method == 'POST':
        form = WomensProgramForm(request.POST)
        if form.is_valid():
            program = form.save(commit=False)
            program.created_by = request.user
            
            # Set jurisdiction based on user's role
            if request.user.role == 'ZONAL':
                program.zone = request.user.zone
            elif request.user.role == 'LGA':
                program.lga = request.user.lga
                program.zone = request.user.zone
            
            program.save()
            messages.success(request, f'Women\'s program "{program.title}" created successfully!')
            return redirect('staff:womens_programs_list')
    else:
        form = WomensProgramForm()
    
    context = {
        'form': form,
    }
    return render(request, 'staff/womens_programs/form.html', context)


@strict_role_required('Director of Women\'s Development', 'Assistant Director of Women\'s Development', 'LGA Women\'s Development Officer')
def edit_womens_program(request, program_id):
    """Edit an existing women's program"""
    from .forms import WomensProgramForm
    
    program = get_object_or_404(_scoped_programmes(WomensProgram, request.user), pk=program_id)
    
    if request.method == 'POST':
        form = WomensProgramForm(request.POST, instance=program)
        if form.is_valid():
            form.save()
            messages.success(request, f'Women\'s program "{program.title}" updated successfully!')
            return redirect('staff:womens_programs_list')
    else:
        form = WomensProgramForm(instance=program)
    
    context = {
        'form': form,
        'program': program,
    }
    return render(request, 'staff/womens_programs/form.html', context)


@strict_role_required('Director of Women\'s Development', 'Assistant Director of Women\'s Development', 'LGA Women\'s Development Officer')
def delete_womens_program(request, program_id):
    """Delete a women's program"""
    program = get_object_or_404(_scoped_programmes(WomensProgram, request.user), pk=program_id)
    
    if request.method == 'POST':
        program_title = program.title
        program.delete()
        messages.success(request, f'Women\'s program "{program_title}" deleted successfully!')
        return redirect('staff:womens_programs_list')
    
    context = {
        'program': program,
    }
    return render(request, 'staff/womens_programs/delete.html', context)


@strict_role_required('Director of Women\'s Development', 'Assistant Director of Women\'s Development', 'LGA Women\'s Development Officer')
def manage_program_participants(request, program_id):
    """Manage participants for a women's program"""
    
    # Filter programs by jurisdiction to prevent IDOR
    if request.user.role == 'STATE':
        programs = WomensProgram.objects.all()
        female_members = User.objects.filter(status='VERIFIED', gender='F')
    elif request.user.role == 'ZONAL':
        programs = WomensProgram.objects.filter(
            models.Q(zone=request.user.zone) | models.Q(zone__isnull=True, lga__isnull=True)
        )
        female_members = User.objects.filter(status='VERIFIED', gender='F', zone=request.user.zone)
    elif request.user.role == 'LGA':
        programs = WomensProgram.objects.filter(
            models.Q(lga=request.user.lga) | models.Q(zone=request.user.zone, lga__isnull=True) | models.Q(zone__isnull=True, lga__isnull=True)
        )
        female_members = User.objects.filter(status='VERIFIED', gender='F', lga=request.user.lga)
    else:
        programs = WomensProgram.objects.none()
        female_members = User.objects.none()
    
    program = get_object_or_404(programs, pk=program_id)
    
    if request.method == 'POST':
        selected_participants = request.POST.getlist('participants')
        # Validate that all selected participants are within jurisdiction
        valid_member_ids = set(female_members.values_list('id', flat=True))
        validated_participants = [p_id for p_id in selected_participants if int(p_id) in valid_member_ids]
        
        program.participants.set(validated_participants)
        messages.success(request, f'Participants updated for "{program.title}"!')
        return redirect('staff:womens_programs_list')
    
    current_participants = program.participants.values_list('id', flat=True)
    
    context = {
        'program': program,
        'female_members': female_members.order_by('last_name', 'first_name'),
        'current_participants': list(current_participants),
    }
    return render(request, 'staff/womens_programs/manage_participants.html', context)


# FAQ Management Views

@specific_role_required('Assistant General Secretary')
def faq_list(request):
    """List all FAQs for management"""
    from core.models import FAQ
    
    faqs = FAQ.objects.all().order_by('order', '-created_at')
    
    context = {
        'faqs': faqs,
    }
    return render(request, 'staff/faq/list.html', context)


@specific_role_required('Assistant General Secretary')
def create_faq(request):
    """Create a new FAQ"""
    from .forms import FAQForm
    
    if request.method == 'POST':
        form = FAQForm(request.POST)
        if form.is_valid():
            faq = form.save()
            messages.success(request, 'FAQ created successfully!')
            return redirect('staff:faq_list')
    else:
        form = FAQForm()
    
    context = {
        'form': form,
    }
    return render(request, 'staff/faq/form.html', context)


@specific_role_required('Assistant General Secretary')
def edit_faq(request, faq_id):
    """Edit an existing FAQ"""
    from core.models import FAQ
    from .forms import FAQForm
    
    faq = get_object_or_404(FAQ, pk=faq_id)
    
    if request.method == 'POST':
        form = FAQForm(request.POST, instance=faq)
        if form.is_valid():
            form.save()
            messages.success(request, 'FAQ updated successfully!')
            return redirect('staff:faq_list')
    else:
        form = FAQForm(instance=faq)
    
    context = {
        'form': form,
        'faq': faq,
    }
    return render(request, 'staff/faq/form.html', context)


@specific_role_required('Assistant General Secretary')
def delete_faq(request, faq_id):
    """Delete an FAQ"""
    from core.models import FAQ
    
    faq = get_object_or_404(FAQ, pk=faq_id)
    
    if request.method == 'POST':
        faq.delete()
        messages.success(request, 'FAQ deleted successfully!')
        return redirect('staff:faq_list')
    
    context = {
        'faq': faq,
    }
    return render(request, 'staff/faq/delete.html', context)


@specific_role_required('Assistant General Secretary')
def toggle_faq_status(request, faq_id):
    """Toggle FAQ active/inactive status"""
    from core.models import FAQ
    
    faq = get_object_or_404(FAQ, pk=faq_id)
    faq.is_active = not faq.is_active
    faq.save()
    
    status = "activated" if faq.is_active else "deactivated"
    messages.success(request, f'FAQ "{faq.question[:50]}..." {status} successfully!')
    return redirect('staff:faq_list')


# Legal Review Views

@specific_role_required('Legal & Ethics Adviser')
def legal_review_queue(request):
    """View pending disciplinary actions for legal review"""
    
    # Get disciplinary actions that need legal review (not warnings, not already legally reviewed)
    pending_actions = DisciplinaryAction.objects.filter(
        legal_reviewed_by__isnull=True,
        status='PENDING'
    ).exclude(action_type='WARNING').order_by('-created_at')
    
    # Get actions already reviewed by this legal adviser
    reviewed_actions = DisciplinaryAction.objects.filter(
        legal_reviewed_by=request.user
    ).order_by('-legal_reviewed_at')[:20]
    
    context = {
        'pending_actions': pending_actions,
        'reviewed_actions': reviewed_actions,
    }
    return render(request, 'staff/legal_review/queue.html', context)


@specific_role_required('Legal & Ethics Adviser')
def legal_review_action(request, action_id):
    """Legal review of a disciplinary action"""
    from .forms import LegalReviewForm

    action = get_object_or_404(DisciplinaryAction, pk=action_id)

    if action.legal_reviewed_by:
        messages.warning(request, 'This action has already been legally reviewed.')
        return redirect('staff:legal_review_queue')

    if request.method == 'POST':
        form = LegalReviewForm(request.POST)
        if form.is_valid():
            # §32 W-02: legal advice is recorded through the shared
            # service, which bars the proposer and the subject and
            # never substitutes for the Decision 2 decision.
            from .services.discipline import DisciplineError, record_legal_advice
            try:
                record_legal_advice(
                    request.user, action, form.cleaned_data['legal_opinion'],
                    form.cleaned_data.get('legal_approved', False))
            except DisciplineError as error:
                messages.error(request, error.message)
                return redirect('staff:legal_review_queue')

            status = "approved" if action.legal_approved else "rejected"
            messages.success(request, f'Legal review completed. Action {status}.')
            return redirect('staff:legal_review_queue')
    else:
        form = LegalReviewForm()
    
    context = {
        'form': form,
        'action': action,
    }
    return render(request, 'staff/legal_review/review_form.html', context)


# Youth Program Management Views

@strict_role_required('Director of Youth Development')
def youth_programs_list(request):
    """List all youth programs"""
    from .models import YouthProgram
    
    user = request.user
    
    # Filter programs based on user's jurisdiction
    if user.role == 'STATE':
        programs = YouthProgram.objects.all()
    elif user.role == 'ZONAL':
        programs = YouthProgram.objects.filter(
            models.Q(zone=user.zone) | models.Q(zone__isnull=True, lga__isnull=True)
        )
    elif user.role == 'LGA':
        programs = YouthProgram.objects.filter(
            models.Q(lga=user.lga) | models.Q(zone=user.zone, lga__isnull=True) | models.Q(zone__isnull=True, lga__isnull=True)
        )
    else:
        programs = YouthProgram.objects.none()
    
    programs = programs.order_by('-created_at')
    
    context = {
        'programs': programs,
    }
    return render(request, 'staff/youth_programs/list.html', context)


@strict_role_required('Director of Youth Development')
def create_youth_program(request):
    """Create a new youth program"""
    from .forms import YouthProgramForm
    from .models import YouthProgram
    
    if request.method == 'POST':
        form = YouthProgramForm(request.POST)
        if form.is_valid():
            program = form.save(commit=False)
            program.created_by = request.user
            _set_programme_jurisdiction(program, request.user)
            program.save()
            messages.success(request, 'Youth program created successfully!')
            return redirect('staff:youth_programs_list')
    else:
        form = YouthProgramForm()
    
    context = {
        'form': form,
    }
    return render(request, 'staff/youth_programs/form.html', context)


@strict_role_required('Director of Youth Development')
def edit_youth_program(request, program_id):
    """Edit an existing youth program"""
    from .forms import YouthProgramForm
    from .models import YouthProgram
    
    program = get_object_or_404(_scoped_programmes(YouthProgram, request.user), pk=program_id)
    
    if request.method == 'POST':
        form = YouthProgramForm(request.POST, instance=program)
        if form.is_valid():
            form.save()
            messages.success(request, 'Youth program updated successfully!')
            return redirect('staff:youth_programs_list')
    else:
        form = YouthProgramForm(instance=program)
    
    context = {
        'form': form,
        'program': program,
    }
    return render(request, 'staff/youth_programs/form.html', context)


@strict_role_required('Director of Youth Development')
def delete_youth_program(request, program_id):
    """Delete a youth program"""
    from .models import YouthProgram
    
    program = get_object_or_404(_scoped_programmes(YouthProgram, request.user), pk=program_id)
    
    if request.method == 'POST':
        program.delete()
        messages.success(request, 'Youth program deleted successfully!')
        return redirect('staff:youth_programs_list')
    
    context = {
        'program': program,
    }
    return render(request, 'staff/youth_programs/delete.html', context)


@strict_role_required('Director of Youth Development')
def manage_youth_participants(request, program_id):
    """Manage participants for a youth program"""
    from .models import YouthProgram
    
    # Filter programs by jurisdiction to prevent IDOR
    if request.user.role == 'STATE':
        programs = YouthProgram.objects.all()
        members = User.objects.filter(status='VERIFIED')
    elif request.user.role == 'ZONAL':
        programs = YouthProgram.objects.filter(
            models.Q(zone=request.user.zone) | models.Q(zone__isnull=True, lga__isnull=True)
        )
        members = User.objects.filter(status='VERIFIED', zone=request.user.zone)
    elif request.user.role == 'LGA':
        programs = YouthProgram.objects.filter(
            models.Q(lga=request.user.lga) | models.Q(zone=request.user.zone, lga__isnull=True) | models.Q(zone__isnull=True, lga__isnull=True)
        )
        members = User.objects.filter(status='VERIFIED', lga=request.user.lga)
    else:
        programs = YouthProgram.objects.none()
        members = User.objects.none()
    
    program = get_object_or_404(programs, pk=program_id)
    
    if request.method == 'POST':
        selected_participants = request.POST.getlist('participants')
        # Validate that all selected participants are within jurisdiction
        valid_member_ids = set(members.values_list('id', flat=True))
        validated_participants = [p_id for p_id in selected_participants if int(p_id) in valid_member_ids]
        
        program.participants.set(validated_participants)
        messages.success(request, f'Participants updated for "{program.title}"!')
        return redirect('staff:youth_programs_list')
    
    current_participants = program.participants.values_list('id', flat=True)
    
    context = {
        'program': program,
        'members': members.order_by('last_name', 'first_name'),
        'current_participants': list(current_participants),
    }
    return render(request, 'staff/youth_programs/manage_participants.html', context)


# Welfare Program Management Views

@strict_role_required('Director of Member Support & Welfare', 'LGA Member Support Officer')
def welfare_programs_list(request):
    """List all welfare programs"""
    from .models import WelfareProgram
    
    user = request.user
    
    # Filter programs based on user's jurisdiction
    if user.role == 'STATE':
        programs = WelfareProgram.objects.all()
    elif user.role == 'ZONAL':
        programs = WelfareProgram.objects.filter(
            models.Q(zone=user.zone) | models.Q(zone__isnull=True, lga__isnull=True)
        )
    elif user.role == 'LGA':
        programs = WelfareProgram.objects.filter(
            models.Q(lga=user.lga) | models.Q(zone=user.zone, lga__isnull=True) | models.Q(zone__isnull=True, lga__isnull=True)
        )
    else:
        programs = WelfareProgram.objects.none()
    
    programs = programs.order_by('-created_at')
    
    context = {
        'programs': programs,
    }
    return render(request, 'staff/welfare_programs/list.html', context)


@strict_role_required('Director of Member Support & Welfare', 'LGA Member Support Officer')
def create_welfare_program(request):
    """Create a new welfare program"""
    from .forms import WelfareProgramForm
    from .models import WelfareProgram
    
    if request.method == 'POST':
        form = WelfareProgramForm(request.POST)
        if form.is_valid():
            program = form.save(commit=False)
            program.created_by = request.user
            _set_programme_jurisdiction(program, request.user)
            program.save()
            messages.success(request, 'Welfare program created successfully!')
            return redirect('staff:welfare_programs_list')
    else:
        form = WelfareProgramForm()
    
    context = {
        'form': form,
    }
    return render(request, 'staff/welfare_programs/form.html', context)


@strict_role_required('Director of Member Support & Welfare', 'LGA Member Support Officer')
def edit_welfare_program(request, program_id):
    """Edit an existing welfare program"""
    from .forms import WelfareProgramForm
    from .models import WelfareProgram
    
    program = get_object_or_404(_scoped_programmes(WelfareProgram, request.user), pk=program_id)
    
    if request.method == 'POST':
        form = WelfareProgramForm(request.POST, instance=program)
        if form.is_valid():
            form.save()
            messages.success(request, 'Welfare program updated successfully!')
            return redirect('staff:welfare_programs_list')
    else:
        form = WelfareProgramForm(instance=program)
    
    context = {
        'form': form,
        'program': program,
    }
    return render(request, 'staff/welfare_programs/form.html', context)


@strict_role_required('Director of Member Support & Welfare', 'LGA Member Support Officer')
def delete_welfare_program(request, program_id):
    """Delete a welfare program"""
    from .models import WelfareProgram
    
    program = get_object_or_404(_scoped_programmes(WelfareProgram, request.user), pk=program_id)
    
    if request.method == 'POST':
        program.delete()
        messages.success(request, 'Welfare program deleted successfully!')
        return redirect('staff:welfare_programs_list')
    
    context = {
        'program': program,
    }
    return render(request, 'staff/welfare_programs/delete.html', context)


@strict_role_required('Director of Member Support & Welfare', 'LGA Member Support Officer')
def manage_welfare_beneficiaries(request, program_id):
    """Manage beneficiaries for a welfare program"""
    from .models import WelfareProgram
    
    # Filter programs by jurisdiction to prevent IDOR
    if request.user.role == 'STATE':
        programs = WelfareProgram.objects.all()
        members = User.objects.filter(status='VERIFIED')
    elif request.user.role == 'ZONAL':
        programs = WelfareProgram.objects.filter(
            models.Q(zone=request.user.zone) | models.Q(zone__isnull=True, lga__isnull=True)
        )
        members = User.objects.filter(status='VERIFIED', zone=request.user.zone)
    elif request.user.role == 'LGA':
        programs = WelfareProgram.objects.filter(
            models.Q(lga=request.user.lga) | models.Q(zone=request.user.zone, lga__isnull=True) | models.Q(zone__isnull=True, lga__isnull=True)
        )
        members = User.objects.filter(status='VERIFIED', lga=request.user.lga)
    else:
        programs = WelfareProgram.objects.none()
        members = User.objects.none()
    
    program = get_object_or_404(programs, pk=program_id)
    
    if request.method == 'POST':
        selected_beneficiaries = request.POST.getlist('beneficiaries')
        # Validate that all selected beneficiaries are within jurisdiction
        valid_member_ids = set(members.values_list('id', flat=True))
        validated_beneficiaries = [b_id for b_id in selected_beneficiaries if int(b_id) in valid_member_ids]
        
        program.beneficiaries.set(validated_beneficiaries)
        messages.success(request, f'Beneficiaries updated for "{program.title}"!')
        return redirect('staff:welfare_programs_list')
    
    current_beneficiaries = program.beneficiaries.values_list('id', flat=True)
    
    context = {
        'program': program,
        'members': members.order_by('last_name', 'first_name'),
        'current_beneficiaries': list(current_beneficiaries),
    }
    return render(request, 'staff/welfare_programs/manage_beneficiaries.html', context)


# Audit Report Management Views

@specific_role_required('Auditor General')
def create_audit_report(request):
    """Create a new audit report"""
    from donations.forms import AuditReportForm
    from donations.models import AuditReport
    
    if request.method == 'POST':
        form = AuditReportForm(request.POST, request.FILES)
        if form.is_valid():
            audit = form.save(commit=False)
            audit.submitted_by = request.user
            # Get President as submitted_to
            president = User.objects.filter(
                role_definition__title='President',
                status='VERIFIED'
            ).first()
            audit.submitted_to = president
            audit.save()
            messages.success(request, 'Audit report created successfully!')
            return redirect('staff:auditor_general_dashboard')
    else:
        form = AuditReportForm()
    
    context = {
        'form': form,
    }
    return render(request, 'staff/audit_reports/form.html', context)


@specific_role_required('Auditor General')
def edit_audit_report(request, report_id):
    """Edit an existing audit report"""
    from donations.forms import AuditReportForm
    from donations.models import AuditReport
    
    audit = get_object_or_404(AuditReport, pk=report_id, submitted_by=request.user)
    
    if audit.status != 'DRAFT':
        messages.warning(request, 'Only draft audit reports can be edited.')
        return redirect('staff:auditor_general_dashboard')
    
    if request.method == 'POST':
        form = AuditReportForm(request.POST, request.FILES, instance=audit)
        if form.is_valid():
            form.save()
            messages.success(request, 'Audit report updated successfully!')
            return redirect('staff:auditor_general_dashboard')
    else:
        form = AuditReportForm(instance=audit)
    
    context = {
        'form': form,
        'audit': audit,
    }
    return render(request, 'staff/audit_reports/form.html', context)


@specific_role_required('Auditor General')
def submit_audit_report(request, report_id):
    """Submit an audit report to the President"""
    from donations.models import AuditReport
    
    audit = get_object_or_404(AuditReport, pk=report_id, submitted_by=request.user)
    
    if audit.status != 'DRAFT':
        messages.warning(request, 'This audit report has already been submitted.')
        return redirect('staff:auditor_general_dashboard')
    
    if request.method == 'POST':
        audit.status = 'SUBMITTED'
        audit.submitted_at = timezone.now()
        audit.save()
        messages.success(request, 'Audit report submitted successfully to the President!')
        return redirect('staff:auditor_general_dashboard')
    
    context = {
        'audit': audit,
    }
    return render(request, 'staff/audit_reports/submit.html', context)


# Vice President Views

@specific_role_required('Vice President')
def vice_president_staff_directory(request):
    """Advanced staff directory with filtering"""
    
    # Get filter parameters
    zone_id = request.GET.get('zone')
    lga_id = request.GET.get('lga')
    role = request.GET.get('role')
    status = request.GET.get('status', 'VERIFIED')
    
    # Base queryset
    members = User.objects.filter(status=status).order_by('zone__name', 'lga__name', 'last_name')
    
    # Apply filters
    if zone_id:
        members = members.filter(zone_id=zone_id)
    if lga_id:
        members = members.filter(lga_id=lga_id)
    if role:
        members = members.filter(role=role)
    
    # Get filter options
    from leadership.models import Zone, LGA
    zones = Zone.objects.all()
    lgas = LGA.objects.all()
    if zone_id:
        lgas = lgas.filter(zone_id=zone_id)
    
    context = {
        'members': members[:100],  # Limit to 100 for performance
        'zones': zones,
        'lgas': lgas,
        'selected_zone': zone_id,
        'selected_lga': lga_id,
        'selected_role': role,
        'selected_status': status,
    }
    return render(request, 'staff/vice_president/staff_directory.html', context)


@specific_role_required('Vice President')
def vice_president_disciplinary_review(request):
    """View and review disciplinary actions (read-only with comments)"""

    # §32 W-02: scoped by the shared visibility rule (the Vice
    # President sees all cases except cases about themself).
    from .services.discipline import visible_cases
    disciplinary_actions = visible_cases(request.user)
    
    # Filter options
    action_type = request.GET.get('action_type')
    if action_type:
        disciplinary_actions = disciplinary_actions.filter(action_type=action_type)
    
    context = {
        'disciplinary_actions': disciplinary_actions[:50],  # Latest 50
        'selected_action_type': action_type,
    }
    return render(request, 'staff/vice_president/disciplinary_review.html', context)


# Community Outreach Management (PR Officer)

@specific_role_required('Public Relations & Community Engagement Officer')
def create_outreach(request):
    """Create a new community outreach activity"""
    if request.method == 'POST':
        form = CommunityOutreachForm(request.POST)
        if form.is_valid():
            outreach = form.save(commit=False)
            outreach.created_by = request.user
            outreach.save()
            messages.success(request, 'Community outreach activity created successfully!')
            return redirect('staff:outreach_list')
    else:
        form = CommunityOutreachForm()
    
    context = {
        'form': form,
    }
    return render(request, 'staff/outreach/create.html', context)


@specific_role_required('Public Relations & Community Engagement Officer')
def outreach_list(request):
    """List all community outreach activities"""
    outreach_activities = CommunityOutreach.objects.all().order_by('-date')
    
    # Filter by status
    status = request.GET.get('status')
    if status:
        outreach_activities = outreach_activities.filter(status=status)
    
    # Filter by engagement type
    engagement_type = request.GET.get('engagement_type')
    if engagement_type:
        outreach_activities = outreach_activities.filter(engagement_type=engagement_type)
    
    context = {
        'outreach_activities': outreach_activities,
        'selected_status': status,
        'selected_engagement_type': engagement_type,
    }
    return render(request, 'staff/outreach/list.html', context)


@specific_role_required('Public Relations & Community Engagement Officer')
def edit_outreach(request, pk):
    """Edit an existing community outreach activity"""
    outreach = get_object_or_404(CommunityOutreach, pk=pk)
    
    if request.method == 'POST':
        form = CommunityOutreachForm(request.POST, instance=outreach)
        if form.is_valid():
            form.save()
            messages.success(request, 'Community outreach activity updated successfully!')
            return redirect('staff:outreach_list')
    else:
        form = CommunityOutreachForm(instance=outreach)
    
    context = {
        'form': form,
        'outreach': outreach,
    }
    return render(request, 'staff/outreach/edit.html', context)


@specific_role_required('Public Relations & Community Engagement Officer')
def delete_outreach(request, pk):
    """Delete a community outreach activity"""
    outreach = get_object_or_404(CommunityOutreach, pk=pk)
    
    if request.method == 'POST':
        outreach.delete()
        messages.success(request, 'Community outreach activity deleted successfully!')
        return redirect('staff:outreach_list')
    
    context = {
        'outreach': outreach,
    }
    return render(request, 'staff/outreach/delete.html', context)


# Ward Meeting Management

@specific_role_required('Ward Community Lead', 'Ward Administrative Officer')
def create_ward_meeting(request):
    """Create a new ward meeting"""
    if request.method == 'POST':
        form = WardMeetingForm(request.POST, user=request.user)
        if form.is_valid():
            meeting = form.save(commit=False)
            meeting.created_by = request.user
            meeting.save()
            messages.success(request, 'Ward meeting created successfully!')
            return redirect('staff:ward_meetings_list')
    else:
        form = WardMeetingForm(user=request.user)
    
    context = {
        'form': form,
    }
    return render(request, 'staff/ward_meetings/create.html', context)


@specific_role_required('Ward Community Lead', 'Ward Administrative Officer', 'Ward Programmes Officer')
def ward_meetings_list(request):
    """List all ward meetings for the user's ward"""
    if request.user.ward:
        meetings = WardMeeting.objects.filter(ward=request.user.ward).order_by('-date')
    else:
        meetings = WardMeeting.objects.none()
    
    context = {
        'meetings': meetings,
    }
    return render(request, 'staff/ward_meetings/list.html', context)


@specific_role_required('Ward Community Lead', 'Ward Administrative Officer')
def edit_ward_meeting(request, pk):
    """Edit an existing ward meeting"""
    meeting = get_object_or_404(WardMeeting, pk=pk, ward=request.user.ward)
    
    if request.method == 'POST':
        form = WardMeetingForm(request.POST, instance=meeting, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Ward meeting updated successfully!')
            return redirect('staff:ward_meetings_list')
    else:
        form = WardMeetingForm(instance=meeting, user=request.user)
    
    context = {
        'form': form,
        'meeting': meeting,
    }
    return render(request, 'staff/ward_meetings/edit.html', context)


@specific_role_required('Ward Community Lead', 'Ward Administrative Officer', 'Ward Programmes Officer')
def manage_ward_meeting_attendance(request, pk):
    """Manage attendance for a ward meeting"""
    meeting = get_object_or_404(WardMeeting, pk=pk, ward=request.user.ward)
    
    if request.method == 'POST':
        form = WardMeetingAttendanceForm(request.POST, meeting=meeting)
        if form.is_valid():
            count = 0
            for field_name, value in form.cleaned_data.items():
                if field_name.startswith('attendee_') and value:
                    member_id = field_name.split('_')[1]
                    member = User.objects.get(id=member_id)
                    
                    attendance, created = WardMeetingAttendance.objects.get_or_create(
                        meeting=meeting,
                        member=member,
                        defaults={
                            'present': True,
                            'recorded_by': request.user
                        }
                    )
                    
                    if not created:
                        attendance.present = True
                        attendance.recorded_by = request.user
                        attendance.save()
                    
                    count += 1
            
            messages.success(request, f'Attendance recorded for {count} member(s).')
            return redirect('staff:ward_meetings_list')
    else:
        form = WardMeetingAttendanceForm(meeting=meeting)
    
    existing_attendances = meeting.attendance_records.filter(present=True).values_list('member_id', flat=True)
    
    context = {
        'meeting': meeting,
        'form': form,
        'existing_attendances': list(existing_attendances),
    }
    return render(request, 'staff/ward_meetings/manage_attendance.html', context)


@specific_role_required('Ward Community Lead', 'Ward Administrative Officer')
def delete_ward_meeting(request, pk):
    """Delete a ward meeting"""
    meeting = get_object_or_404(WardMeeting, pk=pk, ward=request.user.ward)
    
    if request.method == 'POST':
        meeting.delete()
        messages.success(request, 'Ward meeting deleted successfully!')
        return redirect('staff:ward_meetings_list')
    
    context = {
        'meeting': meeting,
    }
    return render(request, 'staff/ward_meetings/delete.html', context)


@approved_leader_required
def create_announcement(request):
    """Create a new announcement (only for approved leaders)"""
    if request.method == 'POST':
        form = AnnouncementForm(request.POST, user=request.user)
        if form.is_valid():
            announcement = form.save(commit=False)
            announcement.created_by = request.user
            
            try:
                from django.db import transaction
                with transaction.atomic():
                    announcement.full_clean()
                    announcement.save()
                messages.success(request, 'Announcement created successfully! It is now active and visible to the targeted members.')
                return redirect('staff:announcements_list')
            except Exception as e:
                messages.error(request, 'Sorry, the announcement could not be created. Please check the details and try again.')
    else:
        form = AnnouncementForm(user=request.user)
    
    context = {
        'form': form,
    }
    return render(request, 'staff/announcements/create.html', context)


@approved_leader_required
def announcements_list(request):
    """List all announcements created by the current user"""
    announcements = Announcement.objects.filter(created_by=request.user).select_related('target_zone', 'target_lga', 'target_ward')
    
    context = {
        'announcements': announcements,
    }
    return render(request, 'staff/announcements/list.html', context)


@approved_leader_required
def toggle_announcement(request, pk):
    """Toggle announcement active status"""
    announcement = get_object_or_404(Announcement, pk=pk, created_by=request.user)
    
    if request.method == 'POST':
        announcement.is_active = not announcement.is_active
        announcement.save()
        status = 'activated' if announcement.is_active else 'deactivated'
        messages.success(request, f'Announcement has been {status}.')
        return redirect('staff:announcements_list')
    
    context = {
        'announcement': announcement,
    }
    return render(request, 'staff/announcements/toggle.html', context)


@approved_leader_required
def delete_announcement(request, pk):
    """Delete an announcement"""
    announcement = get_object_or_404(Announcement, pk=pk, created_by=request.user)
    
    if request.method == 'POST':
        announcement.delete()
        messages.success(request, 'Announcement deleted successfully!')
        return redirect('staff:announcements_list')
    
    context = {
        'announcement': announcement,
    }
    return render(request, 'staff/announcements/delete.html', context)


# Role name shortening mapping for ID tags
ROLE_SHORTENING = {
    'President': 'President',
    'Vice President': 'Vice President',
    'General Secretary': 'Gen. Secretary',
    'Assistant General Secretary': 'Asst. Secretary',
    'Director of Monitoring & Compliance': 'Dir. Monitoring',
    'Director of Legal Affairs & Ethics': 'Dir. Legal',
    'Director of Finance': 'Dir. Finance',
    'Finance Operations Officer': 'Finance Ops',
    'Director of Community Engagement': 'Dir. Community',
    'Assistant Director of Community Engagement': 'Asst. Community',
    'Director of Programmes & Events': 'Dir. Programmes',
    'Assistant Director of Programmes & Events': 'Asst. Programmes',
    'Director of Audit & Accountability': 'Dir. Audit',
    'Director of Member Support & Welfare': 'Dir. Welfare',
    'Director of Youth Development': 'Dir. Youth',
    'Director of Women\'s Development': 'Dir. Women',
    'Assistant Director of Women\'s Development': 'Asst. Women',
    'Director of Media & Communications': 'Dir. Media',
    'Assistant Director of Media & Communications': 'Asst. Media',
    'Director of Public Relations & Partnerships': 'PR Director',
    'Senatorial Director': 'Sen. Director',
    'Senatorial Administrative Officer': 'Sen. Admin',
    'Senatorial Communications Officer': 'Sen. Comms',
    'LGA Network Lead': 'LGA Lead',
    'LGA Administrative Officer': 'LGA Admin',
    'LGA Communications Officer': 'LGA Comms',
    'LGA Monitoring Officer': 'LGA Monitor',
    'LGA Community Engagement Officer': 'LGA Engagement',
    'LGA Adviser': 'LGA Adviser',
    'LGA Programmes Officer': 'LGA Programs',
    'LGA Member Support Officer': 'LGA Support',
    'LGA Women\'s Development Officer': 'LGA Women',
    'LGA Finance Officer': 'LGA Finance',
    'Ward Community Lead': 'Ward Lead',
    'Ward Monitoring Officer': 'Ward Monitor',
    'Ward Adviser': 'Ward Adviser',
    'Ward Administrative Officer': 'Ward Admin',
    'Ward Communications Officer': 'Ward Comms',
    'Ward Programmes Officer': 'Ward Programs',
    'Ward Finance Officer': 'Ward Finance',
    'Ward Community Support Officer': 'Ward Support',
}

@login_required
def generate_id_tag(request):
    '''Generate an ID card for the logged-in user as a 2-page PDF'''
    from PIL import Image, ImageDraw, ImageFont
    from io import BytesIO
    from django.urls import reverse
    import qrcode
    import os
    from django.conf import settings
    from reportlab.pdfgen import canvas as pdf_canvas
    from django.http import HttpResponse
    from django.contrib import messages
    from django.shortcuts import redirect
    import uuid

    user = request.user
    
    # Block GENERAL members
    if user.role == 'GENERAL':
        messages.error(request, 'General members are not authorized to generate ID cards.')
        return redirect('staff:dashboard')

    # One ID tag per account per calendar month (Africa/Lagos)
    from staff.id_tags import id_tag_limit_reached, limit_message
    if id_tag_limit_reached(user):
        messages.error(request, limit_message())
        return redirect('staff:dashboard')

    # Load templates
    front_path = os.path.join(settings.STATIC_ROOT, 'images', 'id_card_front.png')
    back_path = os.path.join(settings.STATIC_ROOT, 'images', 'id_card_back.png')
    
    if not os.path.exists(front_path):
        front_path = os.path.join(settings.BASE_DIR, 'static', 'images', 'id_card_front.png')
    if not os.path.exists(back_path):
        back_path = os.path.join(settings.BASE_DIR, 'static', 'images', 'id_card_back.png')
        
    try:
        front_card = Image.open(front_path).convert('RGBA')
        back_card = Image.open(back_path).convert('RGBA')
    except Exception as e:
        messages.error(request, 'Sorry, your ID tag could not be generated because the card templates are unavailable. Please contact the ICT Admin.')
        return redirect('staff:dashboard')
        
    draw_front = ImageDraw.Draw(front_card)
    draw_back = ImageDraw.Draw(back_card)

    # Fonts
    # We must explicitly load a TTF, no default fallback that ignores size!
    def get_font(size, bold=False, italic=False):
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfbase import pdfmetrics
        
        font_dir = os.path.join(settings.BASE_DIR, 'static', 'fonts')
        
        # Determine exact filename based on style
        if bold and italic:
            filename = 'DejaVuSans-BoldOblique.ttf'
            font_name = 'DejaVuSans-BoldOblique'
        elif bold:
            filename = 'DejaVuSans-Bold.ttf'
            font_name = 'DejaVuSans-Bold'
        elif italic:
            filename = 'DejaVuSans-Oblique.ttf'
            font_name = 'DejaVuSans-Oblique'
        else:
            filename = 'DejaVuSans.ttf'
            font_name = 'DejaVuSans'
            
        font_path = os.path.join(font_dir, filename)
        
        # Validate existence
        if not os.path.exists(font_path):
            raise ValueError(f"Missing required font file in repository: {font_path}. Please run collectstatic or commit the font.")
            
        # Register explicitly with ReportLab (per security guidelines)
        try:
            pdfmetrics.registerFont(TTFont(font_name, font_path))
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"ReportLab font registration failed for {font_name}: {e}")
            
        # Load with PIL for the actual image drawing
        try:
            return ImageFont.truetype(font_path, size)
        except IOError:
            raise ValueError(f"Failed to load TrueType font using Pillow: {font_path}")

    # Apply scaling to font sizes relative to 300 DPI high-res requirements
    try:
        font_name = get_font(28, bold=True)      # Scaled up from 22
        font_pos = get_font(26, bold=True)       # Scaled up from 20
        font_branch = get_font(26, bold=True)    # Scaled up from 20
        font_type = get_font(26, bold=True)      # Scaled up from 20
        font_id = get_font(42, bold=True)        # Scaled up from 32
        font_date = get_font(24, bold=True, italic=True) # Scaled up from 18
    except ValueError:
        messages.error(request, 'Sorry, your ID tag could not be generated because a required font is unavailable. Please contact the ICT Admin.')
        return redirect('staff:dashboard')

    # 1. ID Number
    if user.role == 'STATE':
        abbr = 'SHQ'
    elif user.role == 'ZONAL' and user.zone:
        z_name = user.zone.name.lower()
        if 'north' in z_name: abbr = 'NTH'
        elif 'central' in z_name: abbr = 'CTR'
        elif 'south' in z_name: abbr = 'STH'
        else: abbr = user.zone.name[:3].upper()
    elif user.lga:
        abbr = user.lga.name[:3].upper()
    else:
        abbr = 'KPN'
    
    id_number = f"KPN-{abbr}-{user.id:04d}"

    # 2. Member Type
    member_type_map = {
        'STATE': 'State Team',
        'ZONAL': 'Zonal Team',
        'LGA': 'LGA Team',
        'WARD': 'Ward Team'
    }
    member_type = member_type_map.get(user.role, 'Team Member')

    # 3. Branch
    if user.role == 'STATE':
        branch = 'State Head Office'
    elif user.role == 'ZONAL' and user.zone:
        branch = f"{user.zone.name}"
    elif user.role == 'LGA' and user.lga:
        branch = f"{user.lga.name} LGA"
    elif user.role == 'WARD' and user.ward and user.lga:
        branch = f"{user.ward.name} Ward - {user.lga.name}"
    else:
        branch = "Kebbi State"

    # 4. Position
    if user.role_definition:
        role_title = canonical_role_title(user.role_definition.title)
        position = ROLE_SHORTENING.get(role_title, role_title[:20])
    else:
        position = user.get_role_display()

    full_name_raw = user.get_full_name().title()
    name_parts = full_name_raw.split()
    if len(name_parts) >= 3:
        # e.g. "Maryam Sani Magini" -> "Maryam S. Magini"
        full_name = f"{name_parts[0]} {name_parts[1][0]}. {' '.join(name_parts[2:])}"
    else:
        full_name = full_name_raw

    # --- DRAW FRONT CARD ---
    
    # Draw photo (146, 211) to (400, 482) => size 254x271
    target_w = 266
    target_h = 281
    x_offset = 138
    y_offset = 206
    corner_radius = 20

    if user.photo:
        try:
            if hasattr(user.photo, 'url') and user.photo.url.startswith('http'):
                import requests
                response = requests.get(user.photo.url)
                user_photo = Image.open(BytesIO(response.content))
            else:
                user_photo_path = os.path.join(settings.BASE_DIR, user.photo.url.lstrip('/'))
                user_photo = Image.open(user_photo_path)
            
            user_photo = user_photo.convert('RGBA')
            
            # Crop center to match target aspect ratio
            width, height = user_photo.size
            target_ratio = target_w / float(target_h)
            current_ratio = width / float(height)
            
            if current_ratio > target_ratio:
                # too wide
                new_width = int(target_ratio * height)
                left = (width - new_width) // 2
                user_photo = user_photo.crop((left, 0, left + new_width, height))
            else:
                # too tall
                new_height = int(width / target_ratio)
                top = (height - new_height) // 2
                user_photo = user_photo.crop((0, top, width, top + new_height))
                
            # Resize exactly to target dimensions
            user_photo = user_photo.resize((target_w, target_h), Image.Resampling.LANCZOS)
            
            # Create rounded rectangle mask
            mask = Image.new("L", (target_w, target_h), 0)
            mask_draw = ImageDraw.Draw(mask)
            mask_draw.rounded_rectangle((0, 0, target_w, target_h), radius=corner_radius, fill=255)
            
            # Paste using mask
            front_card.paste(user_photo, (x_offset, y_offset), mask=mask)
            
        except Exception as e:
            # Optionally log error, but continue building the card
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error drawing photo on ID card: {e}")
            
    # Draw Vertical ID (X: 24, Y: 227)
    id_img = Image.new('RGBA', (400, 100), (255, 255, 255, 0))
    id_draw = ImageDraw.Draw(id_img)
    id_draw.text((0, 0), id_number, fill=(255, 255, 255, 255), font=font_id) # White
    # Crop to exact text bounding box
    bbox = id_draw.textbbox((0, 0), id_number, font=font_id)
    id_img = id_img.crop(bbox)
    id_img = id_img.rotate(90, expand=True)
    x_pos = 24 + (63 - id_img.size[0]) // 2
    front_card.paste(id_img, (x_pos, 242), id_img)

    # Draw Text fields
    draw_front.text((278, 532), full_name, fill=(0, 0, 0, 255), font=font_name)
    draw_front.text((304, 587), position.title(), fill=(0, 0, 0, 255), font=font_pos)
    draw_front.text((304, 637), branch.title(), fill=(0, 0, 0, 255), font=font_branch)
    draw_front.text((375, 693), member_type.title(), fill=(0, 0, 0, 255), font=font_type)

    # --- DRAW BACK CARD ---
    # QR Code (53, 750) Size 119x113
    profile_url = request.build_absolute_uri(reverse('core:view_profile', args=[user.id]))
    qr = qrcode.QRCode(version=1, box_size=10, border=0)
    qr.add_data(profile_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color='black', back_color='white').convert('RGBA')
    qr_img = qr_img.resize((119, 113), Image.Resampling.LANCZOS)
    back_card.paste(qr_img, (53, 750), qr_img)

    # Issue Date (159, 950)
    if user.date_approved:
        issue_date_str = user.date_approved.strftime('%d %b %Y')
    else:
        issue_date_str = user.created_at.strftime('%d %b %Y')
    draw_back.text((159, 943), issue_date_str, fill=(255, 255, 255, 255), font=font_date)

    # --- PDF GENERATION ---
    pdf_buffer = BytesIO()
    
    # High-resolution sizes
    page_width, page_height = front_card.size
    
    # Increase DPI/Scale for print quality to standard 300 DPI sizes
    c = pdf_canvas.Canvas(pdf_buffer, pagesize=(page_width, page_height))
    
    # Temp files
    uid = str(uuid.uuid4())
    temp_front = os.path.join(settings.BASE_DIR, f'temp_id_front_{uid}.png')
    temp_back = os.path.join(settings.BASE_DIR, f'temp_id_back_{uid}.png')

    # Save as full-quality PNG with specific 300 DPI metadata. (Round
    # 4 briefly embedded the cards as JPEG q85 to stay under a 400 KB
    # size cap; the owner lifted that cap on 2026-11-25 — the app
    # cache lives on the phone, not in any database — so the original
    # PNG embedding is restored.)
    front_card.save(temp_front, format='PNG', dpi=(300, 300))
    back_card.save(temp_back, format='PNG', dpi=(300, 300))
    
    # Page 1 (Front)
    c.drawImage(temp_front, 0, 0, width=page_width, height=page_height, preserveAspectRatio=True)
    c.showPage()
    
    # Page 2 (Back)
    c.drawImage(temp_back, 0, 0, width=page_width, height=page_height, preserveAspectRatio=True)
    c.showPage()
    c.save()
    
    # Cleanup
    if os.path.exists(temp_front): os.remove(temp_front)
    if os.path.exists(temp_back): os.remove(temp_back)
    
    pdf_buffer.seek(0)
    response = HttpResponse(pdf_buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{user.username}_id_card.pdf"'

    from staff.id_tags import record_generation
    record_generation(user)

    return response

# ──────────────────────────────────────────────────────────────────────────────
# TRUSTED REPORTER SYSTEM
# Only President and Director of Media & Communications can grant/revoke
# ──────────────────────────────────────────────────────────────────────────────

@specific_role_required('President', 'Director of Media & Communications')
def trusted_reporters_list(request):
    """View all Community Reporters eligible for promotion to Trusted Reporter."""
    community_reporters = User.objects.filter(
        status='VERIFIED',
        reporter_level='COMMUNITY_REPORTER'
    ).order_by('last_name', 'first_name')

    trusted_reporters = User.objects.filter(
        status='VERIFIED',
        is_trusted_reporter=True
    ).order_by('last_name', 'first_name')

    # §31: the first rung of the ladder — verified members with no
    # reporter level yet. promote_to_community_reporter existed as an
    # endpoint but no page listed these members or linked the action,
    # so a member could never be made a Community Reporter in the UI.
    eligible_members = User.objects.filter(
        status='VERIFIED',
        reporter_level='MEMBER',
        is_trusted_reporter=False
    ).order_by('last_name', 'first_name')[:100]

    context = {
        'community_reporters': community_reporters,
        'trusted_reporters': trusted_reporters,
        'eligible_members': eligible_members,
    }
    return render(request, 'staff/trusted_reporters.html', context)


@specific_role_required('President', 'Director of Media & Communications')
def promote_to_community_reporter(request, user_id):
    """Promote a verified member to Community Reporter level."""
    if request.method == 'POST':
        member = get_object_or_404(User, id=user_id, status='VERIFIED')
        member.reporter_level = 'COMMUNITY_REPORTER'
        member.save()
        messages.success(request, f'{member.get_full_name()} has been promoted to Community Reporter.')
    return redirect('staff:trusted_reporters_list')


@specific_role_required('President', 'Director of Media & Communications')
def promote_to_trusted_reporter(request, user_id):
    """Promote a Community Reporter to Trusted Reporter. Requires POST for CSRF safety."""
    if request.method == 'POST':
        member = get_object_or_404(User, id=user_id, status='VERIFIED')
        member.reporter_level = 'TRUSTED_REPORTER'
        member.is_trusted_reporter = True
        member.save()
        messages.success(request, f'{member.get_full_name()} is now a KPN Trusted Reporter.')
    return redirect('staff:trusted_reporters_list')


@specific_role_required('President', 'Director of Media & Communications')
def revoke_trusted_reporter(request, user_id):
    """Revoke Trusted Reporter status. Demotes back to Community Reporter."""
    if request.method == 'POST':
        member = get_object_or_404(User, id=user_id, is_trusted_reporter=True)
        member.reporter_level = 'COMMUNITY_REPORTER'
        member.is_trusted_reporter = False
        member.save()
        messages.warning(request, f'Trusted Reporter status has been revoked from {member.get_full_name()}.')
    return redirect('staff:trusted_reporters_list')


# ──────────────────────────────────────────────────────────────────────────────
# COMMUNITY REPORTS NEWSROOM WORKFLOW
# Only Media Director and President can review community reports
# ──────────────────────────────────────────────────────────────────────────────

@specific_role_required('President', 'Director of Media & Communications')
def community_report_review(request, report_id):
    """Newsroom workflow for verifying and publishing community reports."""
    from core.models import CommunityReport, AdvocacyCampaign
    from django.utils import timezone as _tz

    report = get_object_or_404(CommunityReport, id=report_id)

    if request.method == 'POST':
        action = request.POST.get('action')
        info_status = request.POST.get('info_status')
        internal_notes = request.POST.get('internal_notes')

        # Update notes
        if internal_notes:
            report.internal_notes = internal_notes

        # Handle approval/rejection
        if action == 'approve':
            report.status = 'APPROVED'
            if info_status:
                report.info_status = info_status
            messages.success(request, f"Report approved and marked as {info_status or 'VERIFIED'}.")
        elif action == 'reject':
            report.status = 'REJECTED'
            messages.warning(request, "Report has been rejected.")
        elif action == 'under_review':
            report.status = 'UNDER_REVIEW'
            messages.info(request, "Report is now marked as under review.")
        elif action == 'escalate':
            # Priority 2 (brief §2/§E): record the escalation of a
            # documented concern into an advocacy campaign. Staff
            # create the campaign; this only stores the link.
            campaign_id = request.POST.get('escalated_campaign')
            campaign = AdvocacyCampaign.objects.filter(pk=campaign_id).first()
            if campaign:
                report.escalated_campaign = campaign
                report.status = 'ESCALATED'
                messages.success(
                    request,
                    f"Report escalated — linked to the campaign “{campaign.title}”.")
            else:
                messages.error(request, "Choose a campaign to escalate this report to.")

        # Community Voice publication (Priority 2, D-08) is an explicit
        # reviewer decision, handled whenever the Voice panel is part of
        # the submitted form. It never happens automatically.
        if request.POST.get('voice_panel'):
            want_voice = bool(request.POST.get('publish_to_voice'))
            if want_voice and not report.published_to_voice:
                report.published_to_voice = True
                report.voice_published_at = _tz.now()
                if info_status and not report.info_status:
                    report.info_status = info_status
                messages.success(request, "Report published to Community Voice.")
            elif not want_voice and report.published_to_voice:
                report.published_to_voice = False
                report.voice_published_at = None
                messages.info(request, "Report removed from Community Voice.")

        report.save()
        return redirect('staff:media_director_dashboard')

    context = {
        'report': report,
        'campaigns': AdvocacyCampaign.objects.all().order_by('-created_at'),
    }
    return render(request, 'staff/community_report_review.html', context)


from core.models import Opportunity, CommunityInitiative, AdvocacyCampaign
from staff.forms import OpportunityForm, CommunityInitiativeForm, AdvocacyCampaignForm
from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages

# --- MEDIA DIRECTOR / PRESIDENT MANAGEMENT VIEWS ---

def media_director_or_president_required(view_func):
    """Decorator for views that requires user to be President or Director of Media"""
    from django.core.exceptions import PermissionDenied
    from functools import wraps
    
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('account:login')
        if request.user.is_superuser:
            return view_func(request, *args, **kwargs)
        if request.user.role_definition and request.user.role_definition.title in ['President', 'Director of Media & Communications']:
            return view_func(request, *args, **kwargs)
        raise PermissionDenied("You do not have permission to access this page.")
    return _wrapped_view

@media_director_or_president_required
def manage_opportunities(request):
    from core.models import OpportunityReport
    opportunities = Opportunity.objects.all().order_by('-created_at')
    listing_reports = OpportunityReport.objects.filter(
        status='NEW').select_related('opportunity').order_by('-created_at')
    context = {
        'opportunities': opportunities,
        'listing_reports': listing_reports,
    }
    return render(request, 'staff/manage_opportunities.html', context)


@media_director_or_president_required
def opportunity_report_action(request, report_id):
    """Triage one suspicious-listing report (D-07). Upholding a report
    moves the listing to VERIFICATION_PENDING pending re-check; the
    listing is never deleted by a report."""
    from core.models import OpportunityReport
    from django.utils import timezone as _tz
    report = get_object_or_404(OpportunityReport, pk=report_id)
    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action == 'uphold':
            report.status = 'UPHELD'
            opp = report.opportunity
            if opp.status in ('OPEN', 'CLOSING_SOON'):
                opp.status = 'VERIFICATION_PENDING'
                opp.save(update_fields=['status', 'updated_at'])
            messages.success(
                request,
                f'Report upheld. "{opp.title}" is now Verification Pending pending re-check.')
        elif action == 'dismiss':
            report.status = 'DISMISSED'
            messages.success(request, 'Report dismissed.')
        elif action == 'reviewed':
            report.status = 'REVIEWED'
            messages.success(request, 'Report marked reviewed — no action taken.')
        else:
            messages.error(request, 'Unknown action.')
            return redirect('staff:manage_opportunities')
        report.reviewed_by = request.user
        report.reviewed_at = _tz.now()
        report.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
    return redirect('staff:manage_opportunities')

def _notify_opportunity_live(opportunity):
    """§31 (owner, 1 Dec 2026): members are notified when an
    opportunity is posted, whichever path posted it — the staff web
    form included, mirroring the brain and desk publish paths."""
    from core.notifications import notify_all_members
    from django.db import transaction
    transaction.on_commit(lambda oid=opportunity.pk, title=opportunity.title, slug=opportunity.slug: notify_all_members(
        'NEW_OPPORTUNITY', 'New opportunity on KPN', title,
        link=f'/opportunities/{slug}/', target_type='opportunity', target_id=oid))


@media_director_or_president_required
def create_opportunity(request):
    if request.method == 'POST':
        form = OpportunityForm(request.POST, request.FILES)
        if form.is_valid():
            opportunity = form.save()
            if opportunity.status in ('OPEN', 'CLOSING_SOON'):
                _notify_opportunity_live(opportunity)
            messages.success(request, 'Opportunity created successfully.')
            return redirect('staff:manage_opportunities')
    else:
        form = OpportunityForm()

    context = {'form': form, 'title': 'Create Opportunity'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def edit_opportunity(request, pk):
    opportunity = get_object_or_404(Opportunity, pk=pk)
    was_live = opportunity.status in ('OPEN', 'CLOSING_SOON')
    if request.method == 'POST':
        form = OpportunityForm(request.POST, request.FILES, instance=opportunity)
        if form.is_valid():
            opportunity = form.save()
            # Notify only on the transition into a live state, so
            # routine edits to an already-live listing never re-notify.
            if not was_live and opportunity.status in ('OPEN', 'CLOSING_SOON'):
                _notify_opportunity_live(opportunity)
            messages.success(request, 'Opportunity updated successfully.')
            return redirect('staff:manage_opportunities')
    else:
        form = OpportunityForm(instance=opportunity)
    
    context = {'form': form, 'title': 'Edit Opportunity'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def delete_opportunity(request, pk):
    opportunity = get_object_or_404(Opportunity, pk=pk)
    if request.method == 'POST':
        opportunity.delete()
        messages.success(request, 'Opportunity deleted successfully.')
        return redirect('staff:manage_opportunities')
    context = {'object': opportunity, 'cancel_url': 'staff:manage_opportunities', 'title': 'Delete Opportunity'}
    return render(request, 'staff/confirm_delete.html', context)


@media_director_or_president_required
def manage_community_initiatives(request):
    initiatives = CommunityInitiative.objects.all().order_by('-created_at')
    context = {'initiatives': initiatives}
    return render(request, 'staff/manage_community_initiatives.html', context)

@media_director_or_president_required
def create_community_initiative(request):
    if request.method == 'POST':
        form = CommunityInitiativeForm(request.POST, request.FILES)
        if form.is_valid():
            initiative = form.save()
            messages.success(request, 'Community Initiative created successfully.')
            return redirect('staff:manage_community_initiatives')
    else:
        form = CommunityInitiativeForm()
    
    context = {'form': form, 'title': 'Create Community Initiative'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def edit_community_initiative(request, pk):
    initiative = get_object_or_404(CommunityInitiative, pk=pk)
    if request.method == 'POST':
        form = CommunityInitiativeForm(request.POST, request.FILES, instance=initiative)
        if form.is_valid():
            form.save()
            messages.success(request, 'Community Initiative updated successfully.')
            return redirect('staff:manage_community_initiatives')
    else:
        form = CommunityInitiativeForm(instance=initiative)
    
    context = {'form': form, 'title': 'Edit Community Initiative'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def delete_community_initiative(request, pk):
    initiative = get_object_or_404(CommunityInitiative, pk=pk)
    if request.method == 'POST':
        initiative.delete()
        messages.success(request, 'Community Initiative deleted successfully.')
        return redirect('staff:manage_community_initiatives')
    context = {'object': initiative, 'cancel_url': 'staff:manage_community_initiatives', 'title': 'Delete Community Initiative'}
    return render(request, 'staff/confirm_delete.html', context)


@media_director_or_president_required
def manage_advocacy_campaigns(request):
    campaigns = AdvocacyCampaign.objects.all().order_by('-created_at')
    context = {'campaigns': campaigns}
    return render(request, 'staff/manage_advocacy_campaigns.html', context)

@media_director_or_president_required
def create_advocacy_campaign(request):
    if request.method == 'POST':
        form = AdvocacyCampaignForm(request.POST, request.FILES)
        if form.is_valid():
            campaign = form.save()
            messages.success(request, 'Advocacy Campaign created successfully.')
            return redirect('staff:manage_advocacy_campaigns')
    else:
        form = AdvocacyCampaignForm()
    
    context = {'form': form, 'title': 'Create Advocacy Campaign'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def edit_advocacy_campaign(request, pk):
    campaign = get_object_or_404(AdvocacyCampaign, pk=pk)
    if request.method == 'POST':
        form = AdvocacyCampaignForm(request.POST, request.FILES, instance=campaign)
        if form.is_valid():
            form.save()
            messages.success(request, 'Advocacy Campaign updated successfully.')
            return redirect('staff:manage_advocacy_campaigns')
    else:
        form = AdvocacyCampaignForm(instance=campaign)
    
    context = {'form': form, 'title': 'Edit Advocacy Campaign'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def delete_advocacy_campaign(request, pk):
    campaign = get_object_or_404(AdvocacyCampaign, pk=pk)
    if request.method == 'POST':
        campaign.delete()
        messages.success(request, 'Advocacy Campaign deleted successfully.')
        return redirect('staff:manage_advocacy_campaigns')
    context = {'object': campaign, 'cancel_url': 'staff:manage_advocacy_campaigns', 'title': 'Delete Advocacy Campaign'}
    return render(request, 'staff/confirm_delete.html', context)


# ── Advocacy activity log (Priority 2, brief §E: progress/activities) ──

@media_director_or_president_required
def manage_advocacy_activities(request, pk):
    """Dated progress entries shown on the public campaign page."""
    from .forms import AdvocacyActivityForm
    campaign = get_object_or_404(AdvocacyCampaign, pk=pk)
    if request.method == 'POST':
        form = AdvocacyActivityForm(request.POST)
        if form.is_valid():
            activity = form.save(commit=False)
            activity.campaign = campaign
            activity.save()
            messages.success(request, 'Activity entry added to the campaign log.')
            return redirect('staff:manage_advocacy_activities', pk=campaign.pk)
    else:
        form = AdvocacyActivityForm()
    return render(request, 'staff/manage_advocacy_activities.html', {
        'campaign': campaign,
        'activities': campaign.activities.all(),
        'form': form,
    })


@media_director_or_president_required
def delete_advocacy_activity(request, pk, activity_id):
    campaign = get_object_or_404(AdvocacyCampaign, pk=pk)
    activity = get_object_or_404(campaign.activities, pk=activity_id)
    if request.method == 'POST':
        activity.delete()
        messages.success(request, 'Activity entry removed.')
    return redirect('staff:manage_advocacy_activities', pk=campaign.pk)

@media_director_or_president_required
def manage_patrons(request):
    from core.models import Patron
    patrons = Patron.objects.all().order_by('patron_type', 'order')
    context = {'patrons': patrons}
    return render(request, 'staff/patrons/list.html', context)

@media_director_or_president_required
def create_patron(request):
    from staff.forms import PatronForm
    if request.method == 'POST':
        form = PatronForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, 'Patron created successfully.')
            return redirect('staff:manage_patrons')
    else:
        form = PatronForm()
    
    context = {'form': form, 'title': 'Create Patron', 'cancel_url': 'staff:manage_patrons'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def edit_patron(request, pk):
    from core.models import Patron
    from staff.forms import PatronForm
    patron = get_object_or_404(Patron, pk=pk)
    if request.method == 'POST':
        form = PatronForm(request.POST, request.FILES, instance=patron)
        if form.is_valid():
            form.save()
            messages.success(request, 'Patron updated successfully.')
            return redirect('staff:manage_patrons')
    else:
        form = PatronForm(instance=patron)
    
    context = {'form': form, 'title': 'Edit Patron', 'cancel_url': 'staff:manage_patrons'}
    return render(request, 'staff/form_template.html', context)

@media_director_or_president_required
def delete_patron(request, pk):
    from core.models import Patron
    patron = get_object_or_404(Patron, pk=pk)
    if request.method == 'POST':
        patron.delete()
        messages.success(request, 'Patron deleted successfully.')
        return redirect('staff:manage_patrons')
    context = {'object': patron, 'cancel_url': 'staff:manage_patrons', 'title': 'Delete Patron'}
    return render(request, 'staff/confirm_delete.html', context)
