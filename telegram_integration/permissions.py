"""
KPN Dashboard Access Permission Check
======================================
SINGLE SOURCE OF TRUTH for dashboard access decisions.
Import and call check_dashboard_access(user) in views.
NEVER duplicate this logic in templates or other views.
"""

from django.conf import settings


# These role titles REQUIRE Telegram verification before dashboard access.
# Sourced from KPN spec §2 Category A.
TELEGRAM_REQUIRED_ROLE_TITLES = getattr(settings, 'TELEGRAM_REQUIRED_ROLE_TITLES', [
    # State Executive Team — all 20 positions
    'President',
    'Vice President',
    'General Secretary',
    'Assistant General Secretary',
    'Director of Monitoring & Compliance',
    'Director of Legal Affairs & Ethics',
    'Director of Finance',
    'Finance Operations Officer',
    'Director of Community Engagement',
    'Assistant Director of Community Engagement',
    'Director of Programmes & Events',
    'Assistant Director of Programmes & Events',
    'Director of Audit & Accountability',
    'Director of Member Support & Welfare',
    'Director of Youth Development',
    "Director of Women's Development",
    "Assistant Director of Women's Development",
    'Director of Media & Communications',
    'Assistant Director of Media & Communications',
    'Director of Public Relations & Partnerships',
    # Senatorial Leadership — all 3 roles (applied per zone)
    'Senatorial Director',
    'Senatorial Administrative Officer',
    'Senatorial Communications Officer',
    # LGA — only the Network Lead
    'LGA Network Lead',
    # Ward — only the Community Lead
    'Ward Community Lead',
])


def get_telegram_status(user):
    """
    Return Telegram connection status for a user.
    Returns a dict with:
      connected: bool  — has a TelegramMembership record
      is_active: bool  — is_verified=True (active channel member)
      membership: TelegramMembership or None
    """
    try:
        tm = user.telegram_membership
        return {
            'connected': True,
            'is_active': tm.is_verified,
            'membership': tm,
        }
    except Exception:
        return {
            'connected': False,
            'is_active': False,
            'membership': None,
        }


def requires_telegram(user) -> bool:
    """Return True if this user's role requires Telegram verification for dashboard access.

    §32 W-08: stored legacy titles (e.g. 'State Coordinator',
    'Treasurer', 'LGA Coordinator') are canonicalised through
    leadership.roles.ROLE_ALIASES before comparison — the alias map is
    the provable mapping, and without it a legacy-titled President or
    Finance officer silently bypassed the Telegram requirement.
    """
    if not user.role_definition:
        return False
    from leadership.roles import canonical_role_title
    required = {canonical_role_title(t) for t in TELEGRAM_REQUIRED_ROLE_TITLES}
    return canonical_role_title(user.role_definition.title) in required


def check_dashboard_access(user) -> dict:
    """
    Central dashboard access check.

    Returns:
    {
        'allowed': bool,
        'reason': str,
            Possible values:
            'not_verified'       — account not yet KPN-approved (status != VERIFIED)
            'telegram_required'  — leadership role needs Telegram, not yet verified
            'ok'                 — access granted
        'telegram_active': bool,
        'telegram_required': bool,
        'telegram_status': dict,  — from get_telegram_status()
    }

    IMPORTANT:
    - KPN approval (VERIFIED status) and Telegram verification are SEPARATE concerns.
    - Telegram verification never grants KPN approval.
    - Only VERIFIED members reach the Telegram check.
    """
    tg_status = get_telegram_status(user)
    tg_required = requires_telegram(user)

    if user.status != 'VERIFIED':
        return {
            'allowed': False,
            'reason': 'not_verified',
            'telegram_active': tg_status['is_active'],
            'telegram_required': tg_required,
            'telegram_status': tg_status,
        }

    if tg_required and not tg_status['is_active']:
        return {
            'allowed': False,
            'reason': 'telegram_required',
            'telegram_active': False,
            'telegram_required': True,
            'telegram_status': tg_status,
        }

    return {
        'allowed': True,
        'reason': 'ok',
        'telegram_active': tg_status['is_active'],
        'telegram_required': tg_required,
        'telegram_status': tg_status,
    }
