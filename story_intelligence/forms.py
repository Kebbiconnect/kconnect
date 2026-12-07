from django import forms

from campaigns.models import Campaign

from .models import (
    Claim, ConsentRecord, Correction, EvidenceRecord, Institution, Promise,
    PromiseUpdate, StoryProfile, StorySourceLink, StoryUpdate,
)
from .services import REDACTION_REASON_CATEGORIES

_INPUT = ('block w-full rounded-md border border-gray-300 dark:border-gray-600 '
          'bg-white dark:bg-gray-700 text-gray-900 dark:text-white px-3 py-2 '
          'text-sm focus:outline-none focus:ring-2 focus:ring-kpn-green')


class StoryProfileForm(forms.ModelForm):
    class Meta:
        model = StoryProfile
        fields = ['kind', 'why_it_matters', 'who_is_affected', 'what_is_unknown',
                  'what_to_watch',
                  # Phase 4 — Future Signal framing
                  'signal_observation', 'signal_confidence', 'signal_horizon',
                  'signal_change_condition', 'related_stories',
                  # Phase 4 — Human Impact framing
                  'features_identifiable_people', 'impact_story',
                  # Priority 3 — section themes + who contributed
                  'signal_category', 'impact_category', 'who_contributed']
        widgets = {
            'kind': forms.Select(attrs={'class': _INPUT}),
            'why_it_matters': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'who_is_affected': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'what_is_unknown': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'what_to_watch': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'signal_observation': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'signal_confidence': forms.Select(attrs={'class': _INPUT}),
            'signal_horizon': forms.TextInput(attrs={'class': _INPUT}),
            'signal_change_condition': forms.Textarea(attrs={'class': _INPUT, 'rows': 2}),
            'related_stories': forms.SelectMultiple(attrs={'class': _INPUT, 'size': 6}),
            'signal_category': forms.Select(attrs={'class': _INPUT}),
            'impact_category': forms.Select(attrs={'class': _INPUT}),
            'who_contributed': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
        }

    def __init__(self, *args, article=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['related_stories'].required = False
        # A signal analyses already-published stories, never itself.
        related = Campaign.objects.filter(status='PUBLISHED')
        if article is not None:
            related = related.exclude(pk=article.pk)
        self.fields['related_stories'].queryset = related.order_by('-published_at')
        self.fields['impact_story'].required = False


class StoryUpdateForm(forms.ModelForm):
    publish_now = forms.BooleanField(required=False, label='Publish immediately')

    class Meta:
        model = StoryUpdate
        fields = ['kind', 'title', 'body']
        widgets = {
            'kind': forms.Select(attrs={'class': _INPUT}),
            'title': forms.TextInput(attrs={'class': _INPUT}),
            'body': forms.Textarea(attrs={'class': _INPUT, 'rows': 4}),
        }


class ClaimForm(forms.ModelForm):
    class Meta:
        model = Claim
        fields = ['text', 'status', 'source_name', 'source_url']
        widgets = {
            'text': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'status': forms.Select(attrs={'class': _INPUT}),
            'source_name': forms.TextInput(attrs={'class': _INPUT}),
            'source_url': forms.URLInput(attrs={'class': _INPUT}),
        }


class ClaimStatusForm(forms.Form):
    status = forms.ChoiceField(choices=Claim.STATUS_CHOICES, widget=forms.Select(attrs={'class': _INPUT}))
    reason = forms.CharField(required=False, max_length=300, widget=forms.TextInput(attrs={'class': _INPUT}))


class EvidenceForm(forms.ModelForm):
    class Meta:
        model = EvidenceRecord
        fields = ['kind', 'title', 'url', 'file', 'description', 'is_public', 'claim']
        widgets = {
            'kind': forms.Select(attrs={'class': _INPUT}),
            'title': forms.TextInput(attrs={'class': _INPUT}),
            'url': forms.URLInput(attrs={'class': _INPUT}),
            'description': forms.Textarea(attrs={'class': _INPUT, 'rows': 2}),
            'claim': forms.Select(attrs={'class': _INPUT}),
        }

    def __init__(self, *args, article=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['claim'].required = False
        if article is not None:
            self.fields['claim'].queryset = Claim.objects.filter(article=article)


class CorrectionForm(forms.ModelForm):
    class Meta:
        model = Correction
        fields = ['kind', 'text', 'published', 'update', 'claim']
        widgets = {
            'kind': forms.Select(attrs={'class': _INPUT}),
            'text': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'update': forms.Select(attrs={'class': _INPUT}),
            'claim': forms.Select(attrs={'class': _INPUT}),
        }

    def __init__(self, *args, article=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['update'].required = False
        self.fields['claim'].required = False
        if article is not None:
            self.fields['update'].queryset = StoryUpdate.objects.filter(article=article)
            self.fields['claim'].queryset = Claim.objects.filter(article=article)


class ConsentForm(forms.ModelForm):
    class Meta:
        model = ConsentRecord
        fields = ['subject_descriptor', 'consent_basis', 'notes']
        widgets = {
            'subject_descriptor': forms.TextInput(attrs={'class': _INPUT}),
            'consent_basis': forms.Select(attrs={'class': _INPUT}),
            'notes': forms.Textarea(attrs={'class': _INPUT, 'rows': 2}),
        }


class ArticleVerificationForm(forms.Form):
    verification_status = forms.ChoiceField(
        choices=Campaign.VERIFICATION_STATUS_CHOICES,
        widget=forms.Select(attrs={'class': _INPUT}))
    reason = forms.CharField(required=False, max_length=300, widget=forms.TextInput(attrs={'class': _INPUT}))


class RedactionForm(forms.Form):
    target_type = forms.ChoiceField(choices=[
        ('article', 'The article body'),
        ('update', 'A story update'),
        ('claim', 'A claim'),
        ('evidence', 'An evidence record'),
    ], widget=forms.Select(attrs={'class': _INPUT}))
    target_id = forms.IntegerField(widget=forms.NumberInput(attrs={'class': _INPUT}))
    reason_category = forms.ChoiceField(
        choices=REDACTION_REASON_CATEGORIES, widget=forms.Select(attrs={'class': _INPUT}))


# ─── Phase 2 forms ────────────────────────────────────────────────────────────

class InstitutionForm(forms.ModelForm):
    class Meta:
        model = Institution
        fields = ['name', 'kind', 'contact_note', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': _INPUT}),
            'kind': forms.Select(attrs={'class': _INPUT}),
            'contact_note': forms.TextInput(attrs={'class': _INPUT}),
            'notes': forms.Textarea(attrs={'class': _INPUT, 'rows': 2}),
        }


class PromiseForm(forms.ModelForm):
    """§41: the full Part II field structure, grouped A–E in the
    template. New records enter as Pending review (public_display
    default) and are public only after editorial approval.

    `linked_projects` is a declared (non-model) field: the M2M lives
    on intelligence.Project, so the reverse relation cannot be a
    ModelForm field. Views sync it after save (see
    views.promise_create / promise_save and the staff API create /
    PATCH endpoints)."""

    linked_projects = forms.ModelMultipleChoiceField(
        queryset=None, required=False,
        widget=forms.SelectMultiple(attrs={'class': _INPUT, 'size': 6}),
        help_text='Part X: projects linked to this promise. Linking '
                  'never changes the promise status.')

    class Meta:
        model = Promise
        fields = [
            # A. Promise identity
            'institution', 'title', 'description', 'original_pledge',
            'announced_by', 'official_position', 'announced_on',
            'sector', 'secondary_category', 'promise_type', 'image',
            # B. Geographical classification
            'zone', 'lga', 'ward', 'community', 'geographical_scope',
            'extra_lgas', 'location_needs_review',
            # C. Promise classification
            'expected_outcome', 'expected_timeline', 'baseline_problem',
            'target_population', 'deadline',
            # D. Evidence and source documentation
            'source_type', 'source_title', 'source_publisher',
            'source_pub_date', 'source_name', 'source_url',
            'supporting_sources', 'verification_note',
            # E. Accountability monitoring
            'editorial_confidence', 'reviewer', 'public_display',
            'last_reviewed', 'outstanding_issues',
            'next_verification_action', 'next_check_date',
            'stories',
        ]
        widgets = {
            'institution': forms.Select(attrs={'class': _INPUT}),
            'sector': forms.Select(attrs={'class': _INPUT}),
            'secondary_category': forms.Select(attrs={'class': _INPUT}),
            'promise_type': forms.Select(attrs={'class': _INPUT}),
            'image': forms.ClearableFileInput(attrs={'class': _INPUT}),
            'title': forms.TextInput(attrs={'class': _INPUT}),
            'description': forms.Textarea(attrs={'class': _INPUT, 'rows': 4}),
            'original_pledge': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'announced_by': forms.TextInput(attrs={'class': _INPUT}),
            'official_position': forms.TextInput(attrs={'class': _INPUT}),
            'announced_on': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'expected_outcome': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'expected_timeline': forms.TextInput(attrs={'class': _INPUT}),
            'baseline_problem': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'target_population': forms.Textarea(attrs={'class': _INPUT, 'rows': 2}),
            'source_type': forms.Select(attrs={'class': _INPUT}),
            'source_title': forms.TextInput(attrs={'class': _INPUT}),
            'source_publisher': forms.TextInput(attrs={'class': _INPUT}),
            'source_pub_date': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'source_name': forms.TextInput(attrs={'class': _INPUT}),
            'source_url': forms.URLInput(attrs={'class': _INPUT}),
            'supporting_sources': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'verification_note': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'editorial_confidence': forms.Select(attrs={'class': _INPUT}),
            'reviewer': forms.Select(attrs={'class': _INPUT}),
            'public_display': forms.Select(attrs={'class': _INPUT}),
            'last_reviewed': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'outstanding_issues': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'next_verification_action': forms.Textarea(attrs={'class': _INPUT, 'rows': 2}),
            'deadline': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'zone': forms.Select(attrs={'class': _INPUT}),
            'lga': forms.Select(attrs={'class': _INPUT}),
            'ward': forms.Select(attrs={'class': _INPUT}),
            'community': forms.Select(attrs={'class': _INPUT}),
            'geographical_scope': forms.Select(attrs={'class': _INPUT}),
            'extra_lgas': forms.SelectMultiple(attrs={'class': _INPUT, 'size': 6}),
            'stories': forms.SelectMultiple(attrs={'class': _INPUT, 'size': 6}),
            'linked_projects': forms.SelectMultiple(attrs={'class': _INPUT, 'size': 6}),
            'next_check_date': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from intelligence.models import Project
        self.fields['linked_projects'].queryset = Project.objects.all().order_by('title')
        if self.instance and self.instance.pk:
            self.fields['linked_projects'].initial = list(
                self.instance.linked_projects.values_list('pk', flat=True))
        self.fields['stories'].required = False
        self.fields['stories'].queryset = Campaign.objects.filter(status='PUBLISHED')
        self.fields['linked_projects'].required = False
        # public_display carries the model default (PENDING_REVIEW); the
        # form must not force the editor to pick it on every save.
        self.fields['public_display'].required = False
        for name in ('zone', 'lga', 'ward', 'community', 'deadline', 'next_check_date',
                     'announced_by', 'source_name', 'source_url'):
            self.fields[name].required = False

    def clean(self):
        """§41 / Part XII duplicate prevention: same official (institution)
        + same commitment text (title) + same announcement date is one
        promise, not two. Editing the same record never trips it."""
        cleaned = super().clean()
        # An empty public_display means "not chosen" — the model default
        # (PENDING_REVIEW) applies. Never let a save store a blank value.
        if not cleaned.get('public_display'):
            cleaned['public_display'] = 'PENDING_REVIEW'
        institution = cleaned.get('institution')
        title = (cleaned.get('title') or '').strip()
        announced_on = cleaned.get('announced_on')
        if institution and title and announced_on:
            clash = Promise.objects.filter(
                institution=institution, title__iexact=title,
                announced_on=announced_on)
            if self.instance and self.instance.pk:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise forms.ValidationError(
                    'This promise is already recorded for this institution '
                    'on this date. Open the existing record and update it '
                    'instead of creating a duplicate.')
        return cleaned


class PromiseStatusForm(forms.Form):
    # §41: only the framework (Part III) vocabulary for new changes.
    status = forms.ChoiceField(choices=Promise.FRAMEWORK_STATUS_CHOICES,
                               widget=forms.Select(attrs={'class': _INPUT}))
    note = forms.CharField(required=False, max_length=2000,
                           widget=forms.TextInput(attrs={'class': _INPUT}))


class PromiseUpdateForm(forms.ModelForm):
    new_status = forms.ChoiceField(
        required=False,
        choices=[('', 'No status change')] + list(Promise.FRAMEWORK_STATUS_CHOICES),
        widget=forms.Select(attrs={'class': _INPUT}),
        help_text='Optionally move the promise to a new status with this update.')

    class Meta:
        model = PromiseUpdate
        fields = ['update_date', 'title', 'body', 'evidence_title', 'evidence_url']
        widgets = {
            'update_date': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'title': forms.TextInput(attrs={'class': _INPUT}),
            'body': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'evidence_title': forms.TextInput(attrs={'class': _INPUT}),
            'evidence_url': forms.URLInput(attrs={'class': _INPUT}),
        }


class PromiseVerificationClaimForm(forms.ModelForm):
    class Meta:
        model = Promise
        fields = ['verification_claim']
        widgets = {'verification_claim': forms.Select(attrs={'class': _INPUT})}

    def __init__(self, *args, promise=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['verification_claim'].required = False
        if promise is not None:
            self.fields['verification_claim'].queryset = Claim.objects.filter(
                article__in=promise.stories.all())
        else:
            self.fields['verification_claim'].queryset = Claim.objects.none()


class LinkReportForm(forms.Form):
    report_id = forms.IntegerField(widget=forms.NumberInput(attrs={'class': _INPUT}))
    kind = forms.ChoiceField(choices=StorySourceLink.KIND_CHOICES,
                             widget=forms.Select(attrs={'class': _INPUT}))
