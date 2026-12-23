"""Public LGA news URLs — mounted at /newsroom/lga/ in the root
URLconf (Phase 7). A new URL family added alongside the existing
routes; no existing URL changes. Kept separate from the staff
intelligence URLs, mirroring intelligence.projects_urls.
"""
from django.urls import path

from core.public_cache import public_cache  # §67 anonymous public cache

from . import lga_views

app_name = 'lga_news'

urlpatterns = [
    path('', public_cache(120)(lga_views.lga_index), name='index'),
    path('<slug:slug>/', public_cache(120)(lga_views.lga_detail), name='detail'),
]
