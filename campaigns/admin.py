from django.contrib import admin

from .models import Campaign


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ('title', 'status', 'category', 'is_election_finding',
                    'published_at')
    list_filter = ('status', 'category', 'is_election_finding')
    list_editable = ('is_election_finding',)
    search_fields = ('title', 'subheadline')
