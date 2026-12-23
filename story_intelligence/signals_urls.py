"""Public Future Signal URLs — mounted at /signals/ in the root
URLconf. Kept separate from the editorial story-desk URLs (which live
under /story/) so the public surface stays small and reader-only.
"""
from django.urls import path

from core.public_cache import public_cache  # §67 anonymous public cache

from . import future_signal

app_name = 'signals'

urlpatterns = [
    path('', public_cache(120)(future_signal.signal_list), name='list'),
]
