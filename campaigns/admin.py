from django.contrib import admin

from .models import Campaign, Tag


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    # §58 reader tags (Sports seeded by migration 0013). Tags filter
    # the Newsroom (?tag=sports); they have no page of their own.
    list_display = ('name', 'slug')
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ('title', 'status', 'category', 'is_election_finding',
                    'published_at')
    list_filter = ('status', 'category', 'is_election_finding')
    list_editable = ('is_election_finding',)
    search_fields = ('title', 'subheadline')
