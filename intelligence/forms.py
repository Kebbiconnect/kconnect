from django import forms
from django.core.exceptions import ValidationError

from editorial.forms import SourceForm
from editorial.models import Source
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

class _ProjectFormBase(forms.ModelForm):
    """§43: shared behaviour for the project entry forms.

    The framework fields stay on the model, but the entry forms carry
    only the fields an editor actually fills in, and no help text is
    ever rendered — labels only. The duplicate check (same title +
    same LGA) applies to creating and editing alike; a project with
    no LGA recorded cannot be matched on location, so no dedupe is
    applied to it."""
    category = forms.ChoiceField(choices=list(PROJECT_CATEGORIES))

    class Meta:
        model = Project
        fields = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.help_text = ''
        # public_display carries the model default (PENDING_REVIEW); the
        # form must not force the editor to pick it on every save.
        if 'public_display' in self.fields:
            self.fields['public_display'].required = False
        if 'expected_completion_date' in self.fields:
            self.fields['expected_completion_date'].required = False

    def clean(self):
        cleaned = super().clean()
        # An empty public_display means "not chosen" — the model default
        # (PENDING_REVIEW) applies. Never let a save store a blank value.
        if 'public_display' in self.fields and not cleaned.get('public_display'):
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


class ProjectCreateForm(_ProjectFormBase):
    """§43: the register-a-project form — seven fields, nothing more.
    Status (Announced) and display (Pending review) are set by the
    model defaults, never by the form."""

    class Meta:
        model = Project
        fields = [
            'title', 'summary', 'category', 'institution', 'lga',
            'source_url', 'expected_completion_date',
        ]
        widgets = {
            'title': forms.TextInput(attrs=_INPUT),
            'summary': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'category': forms.Select(attrs=_INPUT),
            'institution': forms.Select(attrs=_INPUT),
            'lga': forms.Select(attrs=_INPUT),
            'source_url': forms.URLInput(attrs=_INPUT),
            'expected_completion_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
        }


class ProjectForm(_ProjectFormBase):
    """§43: the desk edit form — the register fields plus what an
    editor maintains on an existing record: the description,
    outstanding components, the verification fields and the review
    state. Status changes, timeline entries, evidence and promise
    linking use their own forms on the project desk page."""

    class Meta:
        model = Project
        fields = [
            'title', 'summary', 'description', 'category', 'institution',
            'lga', 'source_url', 'expected_completion_date',
            'outstanding_components', 'verification_method',
            'verification_limitations', 'last_verification_date',
            'public_display',
        ]
        widgets = {
            'title': forms.TextInput(attrs=_INPUT),
            'summary': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'description': forms.Textarea(attrs={**_INPUT, 'rows': 4}),
            'category': forms.Select(attrs=_INPUT),
            'institution': forms.Select(attrs=_INPUT),
            'lga': forms.Select(attrs=_INPUT),
            'source_url': forms.URLInput(attrs=_INPUT),
            'expected_completion_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'outstanding_components': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'verification_method': forms.Select(attrs=_INPUT),
            'verification_limitations': forms.Textarea(attrs={**_INPUT, 'rows': 2}),
            'last_verification_date': forms.DateInput(attrs={**_INPUT, 'type': 'date'}),
            'public_display': forms.Select(attrs=_INPUT),
        }


class ProjectPromiseLinkForm(forms.Form):
    """§41 Part X: link a promise to a project with an editorial
    fulfilment assessment. Linking never changes the promise status."""
    # §43: no help text on tracker forms — labels only.
    promise = forms.ModelChoiceField(
        queryset=None, empty_label='— Choose a promise —')
    fulfilment_assessment = forms.ChoiceField(
        choices=[('NOT_ASSESSED', 'Not assessed'),
                 ('ADDRESSES', 'Addresses the commitment'),
                 ('PARTIALLY_FULFILS', 'Partially fulfils the commitment'),
                 ('FULFILS', 'Fulfils the commitment'),
                 ('DOES_NOT_ADDRESS', 'Does not address the commitment')])
    assessment_note = forms.CharField(
        required=False, widget=forms.Textarea(attrs={'rows': 2}))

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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # §43: no help text on tracker forms — labels only.
        for field in self.fields.values():
            field.help_text = ''


class ProjectEvidenceForm(forms.ModelForm):
    class Meta:
        model = ProjectEvidence
        fields = ['kind', 'title', 'url', 'file', 'captured_at',
                  'verification_state', 'is_public']
        widgets = {
            'captured_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # §43: no help text on tracker forms — labels only.
        for field in self.fields.values():
            field.help_text = ''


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
    # §43: no help text on tracker forms — labels only.
    deadline = forms.DateField(
        required=False, widget=forms.DateInput(attrs={'type': 'date'}))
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
