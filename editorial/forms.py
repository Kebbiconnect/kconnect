from django import forms
from django.core.exceptions import ValidationError
from core.models import CommunityVoicePost, VoiceTask
from .models import Source
from .fetch import canonical, hosts_for, FetchError


class VoicePostForm(forms.ModelForm):
    """Manual Community Voice post form (§31, owner 1 Dec 2026): the
    website-UI way to create a voice post and to edit a quote before
    regenerating its card — previously only possible through the
    Django admin. The fields are exactly what the quote card and the
    public feed render: quote body, caption/context, attribution,
    platform, original post link and date, category and LGA."""
    platform = forms.ChoiceField(
        choices=CommunityVoicePost.PLATFORM_CHOICES, required=True)

    class Meta:
        model = CommunityVoicePost
        fields = ['title', 'body', 'context', 'attribution', 'platform',
                  'source_url', 'post_date', 'category', 'lga']
        widgets = {
            'body': forms.Textarea(attrs={'rows': 5}),
            'context': forms.Textarea(attrs={'rows': 5}),
            'post_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['lga'].required = False
        self.fields['post_date'].required = False
        self.fields['context'].required = False

class VoiceTaskForm(forms.ModelForm):
    """Member Voice Task creation form (§40, owner 6 Dec 2026).

    The creator picks the task's actions with three checkboxes —
    Share is pre-checked — and the view builds the task's ``actions``
    list from them in canonical order and lets the model's own
    ``full_clean()`` enforce the one-or-two-actions rule, so the page
    can never save a task the API would reject."""
    action_share = forms.BooleanField(required=False, initial=True, label='Share')
    action_comment = forms.BooleanField(required=False, label='Comment')
    action_like = forms.BooleanField(required=False, label='Like')

    class Meta:
        model = VoiceTask
        fields = ['title', 'post_url', 'closes_at']
        widgets = {
            'closes_at': forms.DateTimeInput(
                attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        }

    def _post_clean(self):
        # Populate the instance's actions from the checkboxes BEFORE
        # the ModelForm's model validation runs, so VoiceTask.clean()
        # judges the real selection, not the empty default.
        if hasattr(self, 'cleaned_data'):
            self.instance.actions = self.selected_actions()
        super()._post_clean()

    def _update_errors(self, errors):
        # VoiceTask.clean() keys its errors by 'actions', which is not
        # a field of this form; Django's default handler raises on
        # such keys. File each error against its form field when it
        # has one, otherwise as a non-field error.
        if hasattr(errors, 'error_dict'):
            for field, field_errors in errors.error_dict.items():
                for error in field_errors:
                    self.add_error(
                        field if field in self.fields else None, error)
        else:
            super()._update_errors(errors)

    def selected_actions(self):
        """The ticked actions, in the model's canonical order."""
        picked = []
        if self.cleaned_data.get('action_share'):
            picked.append(VoiceTask.ACTION_SHARE)
        if self.cleaned_data.get('action_comment'):
            picked.append(VoiceTask.ACTION_COMMENT)
        if self.cleaned_data.get('action_like'):
            picked.append(VoiceTask.ACTION_LIKE)
        return picked


class SourceForm(forms.ModelForm):
    class Meta:
        model=Source
        fields=['name','kind','url','feed','allowed_hosts','keywords','max_items','enabled']
        widgets={'allowed_hosts':forms.Textarea(attrs={'rows':3})}
    def clean(self):
        data=super().clean()
        try:
            self.instance.url=canonical(data.get('url',''))
            self.instance.allowed_hosts=data.get('allowed_hosts','')
            hosts_for(self.instance);data['url']=self.instance.url
        except (FetchError,ValueError):raise ValidationError('Use HTTPS and exact approved hostnames; no credentials, wildcards or custom ports.')
        if not 1<=data.get('max_items',0)<=5:raise ValidationError('Use 1–5 items per source per daily run.')
        return data

class DraftForm(forms.Form):
    version=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    # Article end sections (§47, owner 9 Dec 2026): on a NEWS item the
    # four closing paragraphs are edited in their own boxes at the
    # bottom of the desk form, never inside the body.
    END_SECTION_FIELDS=['what_happened','where_and_when','why_it_matters','verification_note']
    END_SECTION_LABELS={'verification_note':'Verification status'}
    # Source boxes (§48, owner 10 Dec 2026): kinds that publish with
    # source attribution get Source name + Source link boxes at the
    # bottom of the desk form, prefilled from the item, so the owner
    # can put or correct the source before publishing. Saving writes
    # them to item.source_url / original['source_name'] — exactly
    # where the publish paths read them (see services.save_review).
    # REPORT_EDIT/COMMUNITY_EDIT and the internal kinds publish no
    # article and are unchanged.
    SOURCE_FIELDS=['source_name','source_url']
    SOURCE_KINDS={'NEWS','SIGNAL','VOICE','IMPACT','OPPORTUNITY'}
    def __init__(self,*args,item,**kwargs):
        super().__init__(*args,**kwargs)
        names={
            'NEWS':['title','body','category','notes'],
            'OPPORTUNITY':['title','body','provider','category','requirements','benefits','application_link','deadline','notes'],
            'REPORT_EDIT':['title','content','notes'],
            'COMMUNITY_EDIT':['title','what_happened','who_was_involved','why_is_it_important','notes'],
        }.get(item.kind,['title','body','notes'])
        self.end_section_names=list(self.END_SECTION_FIELDS) if item.kind=='NEWS' else []
        self.source_names=list(self.SOURCE_FIELDS) if item.kind in self.SOURCE_KINDS else []
        for name in names+self.end_section_names:
            initial=item.draft.get(name,item.title if name=='title' else '')
            if name=='category' and item.kind in {'NEWS','OPPORTUNITY'}:
                # Category is a dropdown of the REAL backend categories for
                # this kind (news and opportunity lists are different), so a
                # reviewer can never save a category the handoff will reject.
                from campaigns.models import Campaign
                from core.models import Opportunity
                choices=(Campaign.CATEGORY_CHOICES if item.kind=='NEWS' else Opportunity.CATEGORY_CHOICES)
                self.fields[name]=forms.ChoiceField(choices=choices,required=True,initial=initial if initial in dict(choices) else '')
            elif name in self.end_section_names:
                extra={'label':self.END_SECTION_LABELS[name]} if name in self.END_SECTION_LABELS else {}
                self.fields[name]=forms.CharField(required=False,max_length=20000,widget=forms.Textarea(attrs={'rows':4}),initial=initial,**extra)
            else:
                self.fields[name]=forms.CharField(required=name=='title',max_length=300 if name=='title' else 20000,widget=forms.TextInput if name in {'title','provider','deadline','application_link'} else forms.Textarea(attrs={'rows':6}),initial=initial)
        if self.source_names:
            from campaigns.source_backfill import source_name_for
            original=item.original or {}
            self.fields['source_name']=forms.CharField(
                required=False,max_length=200,label='Source name',
                initial=source_name_for(item))
            self.fields['source_url']=forms.URLField(
                required=False,max_length=1000,label='Source link',
                assume_scheme='https',
                initial=item.source_url or original.get('source_url','') or '')
        self.fields['version'].initial=item.version
        self.end_section_bound=[self[name] for name in self.end_section_names]
        self.source_bound=[self[name] for name in self.source_names]
