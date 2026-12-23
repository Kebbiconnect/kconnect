"""Minimal Render readiness: no account data or exception details.

§67 (23 Dec 2026): in emergency traffic-cut mode a successful check
is remembered in-process for 60 seconds, so Render's frequent health
checks do not each run a query against Neon. A failure is never
remembered: the next check retries the database immediately, so a
real outage is still reported on the very next probe.
"""
import logging
import time

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

_last_ok_at = 0.0
_EMERGENCY_OK_TTL = 60


@require_GET
def readiness(request):
    global _last_ok_at
    emergency = bool(getattr(settings, 'KPN_EMERGENCY_TRAFFIC_CUT', False))
    if emergency and (time.monotonic() - _last_ok_at) < _EMERGENCY_OK_TTL:
        return JsonResponse({'status': 'ready'})
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception as exc:
        _last_ok_at = 0.0
        logging.getLogger(__name__).error(
            'Database readiness failed; error type=%s', type(exc).__name__)
        return JsonResponse({'status': 'unavailable'}, status=503)
    _last_ok_at = time.monotonic()
    return JsonResponse({'status': 'ready'})
