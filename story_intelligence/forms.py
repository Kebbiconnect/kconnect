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


class _PromiseFormBase(forms.ModelForm):
    """§43: shared behaviour for the promise entry forms.

    The framework fields stay on the model, but the entry forms carry
    only the fields an editor actually fills in, and no help text is
    ever rendered — labels only. The duplicate check (same institution
    + same commitment text + same announcement date) applies to
    creating and editing alike."""

    class Meta:
        model = Promise
        fields = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.help_text = ''
        # public_display carries the model default (PENDING_REVIEW); the
        # form must not force the editor to pick it on every save.
        if 'public_display' in self.fields:
            self.fields['public_display'].required = False

    def clean(self):
        cleaned = super().clean()
        # An empty public_display means "not chosen" — the model default
        # (PENDING_REVIEW) applies. Never let a save store a blank value.
        if 'public_display' in self.fields and not cleaned.get('public_display'):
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


class PromiseCreateForm(_PromiseFormBase):
    """§43: the record-a-promise form — the nine fields the owner
    listed, plus the tracker image. The image is not a framework
    field: it is the owner's own 24 Nov 2026 feature (a promise
    carries its own photo on the public tracker), so it stays.
    Status (Announced) and display (Pending review) are set by the
    model defaults, never by the form."""

    class Meta:
        model = Promise
        fields = [
            'title', 'description', 'announced_by', 'official_position',
            'institution', 'announced_on', 'sector', 'lga', 'source_url',
            'image',
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': _INPUT}),
            'description': forms.Textarea(attrs={'class': _INPUT, 'rows': 4}),
            'announced_by': forms.TextInput(attrs={'class': _INPUT}),
            'official_position': forms.TextInput(attrs={'class': _INPUT}),
            'institution': forms.Select(attrs={'class': _INPUT}),
            'announced_on': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'sector': forms.Select(attrs={'class': _INPUT}),
            'lga': forms.Select(attrs={'class': _INPUT}),
            'source_url': forms.URLInput(attrs={'class': _INPUT}),
            'image': forms.ClearableFileInput(attrs={'class': _INPUT}),
        }


class PromiseForm(_PromiseFormBase):
    """§43: the desk edit form — the create fields plus what an editor
    maintains on an existing record: the promised deadline, the source
    fields, outstanding issues, review state. Status changes and
    timeline updates use their own forms on the same page, and project
    linking is managed from the project register."""

    class Meta:
        model = Promise
        fields = [
            'institution', 'title', 'description', 'announced_by',
            'official_position', 'announced_on', 'sector', 'lga',
            'deadline',
            'source_name', 'source_url', 'source_type', 'source_title',
            'source_publisher', 'source_pub_date', 'supporting_sources',
            'verification_note',
            'outstanding_issues', 'public_display', 'last_reviewed',
            # §43: the tracker image stays on the edit form too — it
            # is the owner's 24 Nov 2026 promise-photo feature.
            'image',
        ]
        widgets = {
            'institution': forms.Select(attrs={'class': _INPUT}),
            'title': forms.TextInput(attrs={'class': _INPUT}),
            'description': forms.Textarea(attrs={'class': _INPUT, 'rows': 4}),
            'announced_by': forms.TextInput(attrs={'class': _INPUT}),
            'official_position': forms.TextInput(attrs={'class': _INPUT}),
            'announced_on': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'sector': forms.Select(attrs={'class': _INPUT}),
            'lga': forms.Select(attrs={'class': _INPUT}),
            'deadline': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'source_name': forms.TextInput(attrs={'class': _INPUT}),
            'source_url': forms.URLInput(attrs={'class': _INPUT}),
            'source_type': forms.Select(attrs={'class': _INPUT}),
            'source_title': forms.TextInput(attrs={'class': _INPUT}),
            'source_publisher': forms.TextInput(attrs={'class': _INPUT}),
            'source_pub_date': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'supporting_sources': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'verification_note': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'outstanding_issues': forms.Textarea(attrs={'class': _INPUT, 'rows': 3}),
            'public_display': forms.Select(attrs={'class': _INPUT}),
            'last_reviewed': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}),
            'image': forms.ClearableFileInput(attrs={'class': _INPUT}),
        }


class PromiseStatusForm(forms.Form):
    # §41: only the framework (Part III) vocabulary for new changes.
    status = forms.ChoiceField(choices=Promise.FRAMEWORK_STATUS_CHOICES,
                               widget=forms.Select(attrs={'class': _INPUT}))
    note = forms.CharField(required=False, max_length=2000,
                           widget=forms.TextInput(attrs={'class': _INPUT}))


class PromiseUpdateForm(forms.ModelForm):
    # §43: no help text on tracker forms — labels only.
    new_status = forms.ChoiceField(
        required=False,
        choices=[('', 'No status change')] + list(Promise.FRAMEWORK_STATUS_CHOICES),
        widget=forms.Select(attrs={'class': _INPUT}))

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
        # §43: no help text on the promise desk — labels only.
        self.fields['verification_claim'].help_text = ''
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
