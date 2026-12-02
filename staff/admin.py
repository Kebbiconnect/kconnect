from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils import timezone
from .models import User, DisciplinaryAction, WomensProgram, YouthProgram, WelfareProgram, Announcement, IdTagGeneration

def approve_members(modeladmin, request, queryset):
    """Action to approve selected members.

    §31 (owner, 1 Dec 2026): approval must land on the real VERIFIED
    status (this action previously wrote the legacy 'APPROVED' value,
    which is not a membership status at all) and must give the
    applicant the same in-app notification and approval email the
    staff UI and app decision paths send through
    staff.services.member_admin.decide_application."""
    from core.notifications import notify
    from django.db import transaction
    approved_count = 0
    for user in queryset.filter(status__in=('PENDING', 'UNDER_REVIEW')):
        user.status = 'VERIFIED'
        user.approved_by = request.user
        user.date_approved = timezone.now()
        user.save()
        approved_count += 1
        notify(user, notif_type='SUCCESS', title='Membership Approved',
               message='Congratulations! Your KPN membership has been approved.',
               link='/account/dashboard/', event='MEMBER_APPROVED',
               target_type='member', target_id=user.id)

        def _send_approval_email(applicant_id=user.id):
            try:
                from staff.emails import send_account_approved_email
                from staff.models import User as _User
                send_account_approved_email(_User.objects.get(pk=applicant_id))
            except Exception:
                import logging
                logging.getLogger(__name__).exception(
                    'Approval email failed for user pk=%s; approval itself succeeded.', applicant_id)
        transaction.on_commit(_send_approval_email)

    modeladmin.message_user(request, f'{approved_count} member(s) have been approved successfully.')
approve_members.short_description = "Approve selected members"

def suspend_members(modeladmin, request, queryset):
    """Action to suspend selected members"""
    suspended_count = queryset.update(status='SUSPENDED')
    modeladmin.message_user(request, f'{suspended_count} member(s) have been suspended.')
suspend_members.short_description = "Suspend selected members"

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ['username', 'get_full_name', 'role', 'role_definition', 'status', 'zone', 'lga', 'ward', 'date_joined']
    list_filter = ['status', 'role', 'zone', 'lga', 'date_joined']
    search_fields = ['username', 'first_name', 'last_name', 'phone', 'email']
    actions = [approve_members, suspend_members]
    
    fieldsets = BaseUserAdmin.fieldsets + (
        ('KPN Information', {
            'fields': ('phone', 'bio', 'photo', 'role', 'status', 'zone', 'lga', 'ward', 'role_definition', 'facebook_verified', 'date_approved', 'approved_by')
        }),
    )
    
    def get_queryset(self, request):
        """Show pending members at the top"""
        qs = super().get_queryset(request)
        return qs.order_by('status', '-date_joined')

@admin.register(DisciplinaryAction)
class DisciplinaryActionAdmin(admin.ModelAdmin):
    # §32 W-02 / Decision 2: the Django admin must not become a way
    # around the shared discipline service. Decision fields are
    # read-only here — outcomes are produced only by
    # staff.services.discipline.decide_case (which also applies the
    # member status change and notifies the subject); legal fields are
    # read-only because advice is recorded through the legal views.
    list_display = ['user', 'action_type', 'issued_by', 'status', 'decided_by', 'created_at']
    list_filter = ['action_type', 'status', 'is_approved']
    search_fields = ['user__username', 'reason']
    readonly_fields = ['status', 'is_approved', 'approved_by', 'decision_reason',
                       'decided_by', 'decided_at', 'legal_reviewed_by',
                       'legal_opinion', 'legal_approved', 'legal_reviewed_at',
                       'created_at']

@admin.register(WomensProgram)
class WomensProgramAdmin(admin.ModelAdmin):
    list_display = ['title', 'program_type', 'status', 'get_scope', 'start_date', 'get_participant_count']
    list_filter = ['program_type', 'status', 'zone', 'lga']
    search_fields = ['title', 'description']
    filter_horizontal = ['participants']


@admin.register(YouthProgram)
class YouthProgramAdmin(admin.ModelAdmin):
    list_display = ['title', 'program_type', 'status', 'get_scope', 'start_date', 'get_participant_count']
    list_filter = ['program_type', 'status', 'zone', 'lga']
    search_fields = ['title', 'description']
    filter_horizontal = ['participants']


@admin.register(WelfareProgram)
class WelfareProgramAdmin(admin.ModelAdmin):
    list_display = ['title', 'program_type', 'status', 'get_scope', 'start_date', 'get_beneficiary_count', 'budget', 'funds_disbursed']
    list_filter = ['program_type', 'status', 'zone', 'lga']
    search_fields = ['title', 'description']
    filter_horizontal = ['beneficiaries']


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ['title', 'scope', 'get_target_display', 'priority', 'is_active', 'created_by', 'created_at']
    list_filter = ['scope', 'priority', 'is_active', 'target_zone', 'target_lga', 'created_at']
    search_fields = ['title', 'content']
    readonly_fields = ['created_by', 'created_at', 'updated_at']
    
    fieldsets = [
        ('Announcement Details', {
            'fields': ('title', 'content', 'priority')
        }),
        ('Targeting', {
            'fields': ('scope', 'target_zone', 'target_lga', 'target_ward'),
            'description': 'Select the scope and target for this announcement. For GENERAL scope, leave all targets empty.'
        }),
        ('Activation & Expiration', {
            'fields': ('is_active', 'expires_at')
        }),
        ('Metadata', {
            'fields': ('created_by', 'created_at', 'updated_at'),
            'classes': ['collapse']
        })
    ]
    
    def save_model(self, request, obj, form, change):
        if not obj.pk:
            obj.created_by = request.user
        obj.full_clean()
        super().save_model(request, obj, form, change)


@admin.register(IdTagGeneration)
class IdTagGenerationAdmin(admin.ModelAdmin):
    list_display = ['user', 'generated_at']
    list_filter = ['generated_at']
    search_fields = ['user__username']
    readonly_fields = ['user', 'generated_at']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
