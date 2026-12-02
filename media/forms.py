from django import forms
from .models import MediaItem


class MediaUploadForm(forms.Form):
    """Form for uploading multiple media files with captions"""
    caption = forms.CharField(
        widget=forms.Textarea(attrs={
            'rows': 3,
            'class': 'w-full p-3 border rounded dark:bg-gray-700',
            'placeholder': 'Add a caption for your media post...'
        }),
        label='Caption',
        required=True,
        max_length=500
    )
    # §38d: rendered and honoured only for the Director of Media &
    # Communications (see media.views.create_media); other publicity
    # officers never see the tick and cannot set the flag.
    show_on_homepage = forms.BooleanField(
        required=False,
        label='Show on homepage',
        help_text='Feature this photo in the homepage slideshow (the five most recent ticked photos are shown).',
        widget=forms.CheckboxInput(attrs={'class': 'mt-1 h-4 w-4'}),
    )


# Legacy name for backwards compatibility
OpinionUploadForm = MediaUploadForm


class MediaItemEditForm(forms.ModelForm):
    """Form for editing individual media items"""
    class Meta:
        model = MediaItem
        # §38d: show_on_homepage is in the field list so the Director of
        # Media & Communications can untick/retick it; media.views
        # .edit_media removes the field from the form entirely for
        # everyone else, so their edits can never change the flag.
        fields = ['title', 'description', 'media_type', 'show_on_homepage']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'w-full p-3 border rounded dark:bg-gray-700'}),
            'description': forms.Textarea(attrs={'rows': 3, 'class': 'w-full p-3 border rounded dark:bg-gray-700'}),
            'media_type': forms.Select(attrs={'class': 'w-full p-3 border rounded dark:bg-gray-700'}),
            'show_on_homepage': forms.CheckboxInput(attrs={'class': 'mt-1 h-4 w-4'}),
        }
