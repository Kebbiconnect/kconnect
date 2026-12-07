from django import forms
from django.core.exceptions import ValidationError

from editorial.forms import SourceForm
from editorial.models import Source
from leadership.models import Ward
from story_intelligence.models import Institution, Promise

from .models import (
    FRAMEWORK_PROJECT_STATUSES, PROJECT_CATEGORIES, PROJECT_STATUSES, Community, District, FieldReport,
    GeoAlias, IntelligenceCategory, Project, ProjectEvidence,
    ProjectMilestone,
)

_INPUT = {'class': 'block w-full rounded-md border border-gray-300 '
                   'dark:border-gray-600 bg-white dark:bg-gray-700 '
                   'text-gray-900 dark:text-white px-3 py-2 text-sm '
                   'focus:outline-none focus:ring-2 focus:ring-kpn-green'}


class IntelligenceSourceForm(SourceForm):
    """editorial.Source with the intelligence monitoring fields (Doc 04 §3.1)."""

    class Meta(SourceForm.Meta):
        model = Source
        fields = SourceForm.Meta.fields + ['connector_kind', 'poll_interval_minutes', 'home_lga']

    def clean_poll_interval_minutes(self):
        value = self.cleaned_data.get('poll_interval_minutes')
        if value is None or not 5 <= value <= 1440:
            raise ValidationError('Use a poll interval between 5 and 1440 minutes.')
        return value


class GeoAliasForm(forms.ModelForm):
    class Meta:
        model = GeoAlias
        fields = ['alias', 'target_kind', 'lga', 'district', 'ward', 'community', 'geo_entity']


class DistrictForm(forms.ModelForm):
    class Meta:
        model = District
        fields = ['name']


class CommunityForm(forms.ModelForm):
    class Meta:
        model = Community
        fields = ['name', 'ward', 'district']

    def __init__(self, *args, lga=None, **kwargs):
        super().__init__(*args, **kwargs)
        if lga is not None:
            self.fields['ward'].queryset = lga.wards.all()
            self.fields['district'].queryset = District.objects.filter(lga=lga)


# ---------------------------------------------------------------------------
# Phase 5 — project tracker + promise candidate forms.
#
# Integrity rule carried into the forms: the documented-fact fields
# (contractor, contract amount, award/commencement/completion dates)
# are never required — a project is registered with only what a
# source states, and the rest stays blank rather than being filled
# in to satisfy a form.
# ---------------------------------------------------------------------------

class ProjectForm(forms.ModelForm):
    """§41: the full Part IV field structure, grouped A–F in the
    template. New records enter as Pending review (public_display
    default) and are public only after editorial approval."""
    sector = forms.ChoiceField(
        choices=[('', 'Not classified yet')] + list(Promise.SECTOR_CHOICES),
        required=False)
    category = forms.ChoiceField(choices=list(PROJECT_CATEGORIES))

    class Meta:
        model = Project
        fields = [
            # A. Project identity
            'title', 'summary', 'description', 'sector',
            'secondary_category', 'category', 'project_type',
            # B. Institutional responsibility
            'institution', 'sponsor', 'funding_source',
            'contractor_name', 'delivery_partner', 'beneficiaries',
            # C. Project financial information
            'approved_budget', 'contract_amount', 'funding_allocation',
            'funding_released', 'expenditure_recorded',
            'financial_source', 'financial_verification_status',
            # D. Project timeline
            'announcement_date', 'approval_date', 'award_date',
            'commencement_date', 'expected_completion_date',
            'actual_completion_date', 'last_monitoring_date',
            # E. Implementation and progress
            'initial_scope', 'physical_progress', 'financial_progress',
            'completed_components', 'outstanding_components',
            'implementation_challenges', 'quality_observations',
            'beneficiary_feedback',
            # F. Evidence and verification
            'source_url', 'verification_method', 'verification_limitations',
            'reviewer', 'last_verification_date', 'public_display',
            # Geography (Part VII §9)
            'lga', 'ward', 'district', 'community', 'geographical_scope',
            'extra_lgas', 'location_needs_review',
            # Part X linking + desk fields
            'linked_promises', 'assigned_officer',
        ]
        widgets = {
            'title': forms.TextInput(attrs=_INPUT),
            'summary': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'description': forms.Textarea(attrs={**_INPUT, 'rows': 4}),
            'sector': forms.Select(attrs=_INPUT),
            'secondary_category': forms.Select(attrs=_INPUT),
            'category': forms.Select(attrs=_INPUT),
            'project_type': forms.Select(attrs=_INPUT),
            'institution': forms.Select(attrs=_INPUT),
            'sponsor': forms.TextInput(attrs=_INPUT),
            'funding_source': forms.TextInput(attrs=_INPUT),
            'contractor_name': forms.TextInput(attrs=_INPUT),
            'delivery_partner': forms.TextInput(attrs=_INPUT),
            'beneficiaries': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'approved_budget': forms.NumberInput(attrs=_INPUT),
            'contract_amount': forms.NumberInput(attrs=_INPUT),
            'funding_allocation': forms.NumberInput(attrs=_INPUT),
            'funding_released': forms.NumberInput(attrs=_INPUT),
            'expenditure_recorded': forms.NumberInput(attrs=_INPUT),
            'financial_source': forms.TextInput(attrs=_INPUT),
            'financial_verification_status': forms.Select(attrs=_INPUT),
            'announcement_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'approval_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'award_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'commencement_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'expected_completion_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'actual_completion_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'last_monitoring_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'initial_scope': forms.Textarea(attrs={**_INPUT, 'rows': 3}),
            'physical_progress': forms.Textarea(attrs={**_INPUT, 'rows': 3}),
            'financial_progress': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'completed_components': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'outstanding_components': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'implementation_challenges': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'quality_observations': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'beneficiary_feedback': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'source_url': forms.URLInput(attrs=_INPUT),
            'verification_method': forms.Select(attrs=_INPUT),
            'verification_limitations': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'reviewer': forms.Select(attrs=_INPUT),
            'last_verification_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'public_display': forms.Select(attrs=_INPUT),
            'lga': forms.Select(attrs=_INPUT),
            'ward': forms.Select(attrs=_INPUT),
            'district': forms.Select(attrs=_INPUT),
            'community': forms.Select(attrs=_INPUT),
            'geographical_scope': forms.Select(attrs=_INPUT),
            'extra_lgas': forms.SelectMultiple(attrs={**_INPUT, 'size': 6}),
            'location_needs_review': forms.CheckboxInput(attrs={'class': 'h-4 w-4'}),
            'linked_promises': forms.SelectMultiple(attrs={**_INPUT, 'size': 6}),
            'assigned_officer': forms.Select(attrs=_INPUT),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['linked_promises'].required = False
        # public_display carries the model default (PENDING_REVIEW); the
        # form must not force the editor to pick it on every save.
        self.fields['public_display'].required = False
        for name in ('contractor_name', 'contract_amount', 'award_date',
                     'commencement_date', 'expected_completion_date',
                     'approved_budget', 'funding_allocation',
                     'funding_released', 'expenditure_recorded'):
            self.fields[name].required = False
        lga = None
        if self.is_bound:
            raw = self.data.get('lga')
            if raw and str(raw).isdigit():
                from leadership.models import LGA
                lga = LGA.objects.filter(pk=int(raw)).first()
        elif self.instance and self.instance.pk:
            lga = self.instance.lga
        elif self.initial.get('lga'):
            from leadership.models import LGA
            lga = LGA.objects.filter(pk=self.initial['lga']).first()
        if lga is not None:
            self.fields['ward'].queryset = Ward.objects.filter(lga=lga)
            self.fields['district'].queryset = District.objects.filter(lga=lga)
            self.fields['community'].queryset = Community.objects.filter(lga=lga)

    def clean(self):
        """§41 / Part XII duplicate prevention: same project title +
        same location (LGA) is one project, not two. Editing the same
        record never trips it. A project with no LGA recorded cannot be
        matched on location, so no dedupe is applied to it."""
        cleaned = super().clean()
        # An empty public_display means "not chosen" — the model default
        # (PENDING_REVIEW) applies. Never let a save store a blank value.
        if not cleaned.get('public_display'):
            cleaned['public_display'] = 'PENDING_REVIEW'
        title = (cleaned.get('title') or '').strip()
        lga = cleaned.get('lga')
        if title and lga:
            clash = Project.objects.filter(title__iexact=title, lga=lga)
            if self.instance and self.instance.pk:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise forms.ValidationError(
                    'This project is already recorded in this LGA. Open '
                    'the existing record and update it instead of '
                    'creating a duplicate.')
        return cleaned


class ProjectPromiseLinkForm(forms.Form):
    """§41 Part X: link a promise to a project with an editorial
    fulfilment assessment. Linking never changes the promise status."""
    promise = forms.ModelChoiceField(
        queryset=None, empty_label='— Choose a promise —',
        help_text='The promise this project relates to.')
    fulfilment_assessment = forms.ChoiceField(
        choices=[('NOT_ASSESSED', 'Not assessed'),
                 ('ADDRESSES', 'Addresses the commitment'),
                 ('PARTIALLY_FULFILS', 'Partially fulfils the commitment'),
                 ('FULFILS', 'Fulfils the commitment'),
                 ('DOES_NOT_ADDRESS', 'Does not address the commitment')],
        help_text='Your editorial assessment — set by a person, on evidence.')
    assessment_note = forms.CharField(
        required=False, widget=forms.Textarea(attrs={'rows': 2}),
        help_text='Why this assessment was made.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from story_intelligence.models import Promise
        self.fields['promise'].queryset = Promise.objects.all().order_by('-announced_on')


class ProjectStatusForm(forms.Form):
    # §41: only the framework (Part V) vocabulary for new changes.
    status = forms.ChoiceField(choices=list(FRAMEWORK_PROJECT_STATUSES))
    note = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}),
                           required=False)


class ProjectMilestoneForm(forms.ModelForm):
    class Meta:
        model = ProjectMilestone
        fields = ['date', 'title', 'body']
        widgets = {'date': forms.DateInput(attrs={'type': 'date'})}


class ProjectEvidenceForm(forms.ModelForm):
    class Meta:
        model = ProjectEvidence
        fields = ['kind', 'title', 'url', 'file', 'captured_at',
                  'verification_state', 'is_public']
        widgets = {
            'captured_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }


class CandidateConfirmForm(forms.Form):
    """Confirm a promise candidate into a real Promise.

    The institution is chosen from the register or entered by name
    (created on confirm). The deadline is a real date field the
    editor fills ONLY when the stated phrase gives one — it is never
    pre-filled from the detector's phrase.
    """
    institution = forms.ModelChoiceField(
        queryset=Institution.objects.all(), required=False,
        empty_label='— Enter a new institution name below —')
    institution_name = forms.CharField(max_length=200, required=False)
    title = forms.CharField(max_length=250)
    description = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}))
    announced_by = forms.CharField(max_length=200, required=False)
    announced_on = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date'}))
    deadline = forms.DateField(
        required=False, widget=forms.DateInput(attrs={'type': 'date'}),
        help_text='Only if the statement itself announced a date.')
    sector = forms.ChoiceField(
        choices=[('', 'Not classified yet')] + list(Promise.SECTOR_CHOICES),
        required=False)

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('institution') and not (
                cleaned.get('institution_name') or '').strip():
            raise ValidationError(
                'Choose the institution that made this commitment, or '
                'enter its name.')
        return cleaned


# ---------------------------------------------------------------------------
# Phase 6 — security desk, alert rules.
#
# The incident form deliberately has NO field for precise locations,
# coordinates, troop positions or vulnerable-person locations: the
# security path is located at LGA level only (blueprint §14). The
# claims form records a figure only together with the source that
# reported it.
# ---------------------------------------------------------------------------

from leadership.capabilities import ALL_CAPABILITIES  # noqa: E402

from .models import (  # noqa: E402
    ALERT_CHANNELS, AlertRule, IncidentClaim, SecurityIncident,
)


class SecurityIncidentForm(forms.ModelForm):
    class Meta:
        model = SecurityIncident
        fields = ['title', 'incident_type', 'occurred_at', 'lga',
                  'location_text', 'has_offline_detail', 'working_notes']
        widgets = {
            'occurred_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'working_notes': forms.Textarea(attrs={'rows': 5}),
        }


class IncidentClaimForm(forms.ModelForm):
    class Meta:
        model = IncidentClaim
        fields = ['label', 'count', 'source_name', 'source_url']


class FieldReportForm(forms.ModelForm):
    """The field-report form (Phase 7): plain server-rendered fields,
    no JavaScript dependency — built for weak connections."""

    class Meta:
        model = FieldReport
        fields = ['headline', 'report_text', 'lga', 'category',
                  'occurred_at', 'photo']
        widgets = {
            'report_text': forms.Textarea(attrs={'rows': 8}),
            'occurred_at': forms.DateTimeInput(
                attrs={'type': 'datetime-local'}),
        }
        labels = {
            'report_text': 'What happened?',
            'lga': 'LGA',
            'occurred_at': 'When did it happen?',
            'photo': 'Photo evidence (optional)',
        }
        help_texts = {
            'lga': 'The LGA where this happened — you are recording '
                   'it first-hand.',
            'photo': 'One photo, if you have one. It is stored as '
                     'evidence and never published as-is.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from leadership.models import LGA
        self.fields['lga'].queryset = LGA.objects.select_related(
            'zone').order_by('name')
        self.fields['category'].queryset = IntelligenceCategory.objects \
            .order_by('label')
        self.fields['occurred_at'].input_formats = [
            '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S']


class ArticleLocationForm(forms.Form):
    """Add one article↔LGA tag on the staff tagging control."""
    lga = forms.ModelChoiceField(
        queryset=None, label='LGA',
        help_text='The LGA this story belongs to.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from leadership.models import LGA
        self.fields['lga'].queryset = LGA.objects.order_by('name')


class IncidentStatusForm(forms.Form):
    status = forms.ChoiceField(choices=list(SecurityIncident.STATUS))


class RedactForm(forms.Form):
    passage = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 2}),
        help_text='The exact passage to blank out of the working copy. '
                  'The original evidence is never altered.')


class AlertRuleForm(forms.ModelForm):
    channels = forms.MultipleChoiceField(
        choices=list(ALERT_CHANNELS), required=False,
        widget=forms.CheckboxSelectMultiple)
    recipient_capability = forms.ChoiceField(
        choices=[(cap, cap) for cap in ALL_CAPABILITIES])

    class Meta:
        model = AlertRule
        fields = ['enabled', 'channels', 'recipient_capability',
                  'recipient_emails', 'telegram_chat_ids']
        widgets = {
            'recipient_emails': forms.Textarea(attrs={'rows': 3}),
        }
