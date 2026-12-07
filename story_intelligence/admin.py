"""Django admin for the Promise Tracker (§41: the tracker had no admin
registration at all — the editorial desk is the primary entry path,
admin is the fallback). Internal-only fields (contact notes) are never
shown on public pages; admin changes do not bypass the review gate —
a record edited here keeps its public_display value."""
from django.contrib import admin

from .models import Institution, Promise, PromiseUpdate


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ('name', 'kind', 'updated_at')
    list_filter = ('kind',)
    search_fields = ('name',)


@admin.register(Promise)
class PromiseAdmin(admin.ModelAdmin):
    list_display = ('public_code', 'title', 'status', 'public_display',
                    'institution', 'lga', 'announced_on', 'updated_at')
    list_filter = ('status', 'public_display', 'sector', 'promise_type',
                   'editorial_confidence', 'lga')
    search_fields = ('title', 'description', 'announced_by')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(PromiseUpdate)
class PromiseUpdateAdmin(admin.ModelAdmin):
    list_display = ('promise', 'update_date', 'title', 'status_after', 'author')
    list_filter = ('status_after',)
