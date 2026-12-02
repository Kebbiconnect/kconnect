from functools import wraps
from django.shortcuts import redirect, render
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from leadership.roles import canonical_role_title


def dashboard_access_required(view_func):
    """Apply the existing dashboard-entry policy to direct dashboard URLs.

    This does not change functional officer permissions or API workflow policy.
    """
    @wraps(view_func)
    @login_required
    def wrapped(request, *args, **kwargs):
        from telegram_integration.permissions import check_dashboard_access
        access = check_dashboard_access(request.user)
        if not access["allowed"]:
            if access["reason"] == "telegram_required":
                return render(request, "telegram_integration/gate.html",
                              {"user": request.user})
            return render(request, "staff/pending_approval.html")
        return view_func(request, *args, **kwargs)
    return wrapped

def role_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped_view(request, *args, **kwargs):
            if request.user.status != 'VERIFIED':
                messages.error(request, 'Your account is pending verification.')
                return redirect('core:home')
            
            if request.user.role not in allowed_roles:
                messages.error(request, 'You do not have permission to access this page.')
                return redirect('staff:dashboard')
            
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator

def specific_role_required(*role_titles):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped_view(request, *args, **kwargs):
            if request.user.status != 'VERIFIED':
                messages.error(request, 'Your account is pending verification.')
                return redirect('core:home')
            
            # Super Access for President and Director of Media & Communications
            super_roles = ['President', 'Director of Media & Communications']
            actual_title = canonical_role_title(request.user.role_definition.title) if request.user.role_definition else None
            allowed_titles = {canonical_role_title(title) for title in role_titles}
            has_super_access = actual_title in super_roles
            
            if not has_super_access and actual_title not in allowed_titles:
                messages.error(request, 'You do not have permission to access this page.')
                return redirect('staff:dashboard')
            
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator

def strict_role_required(*role_titles):
    """Like specific_role_required but with NO blanket super-access.

    §32 Decision 1 (owner, 1 Dec 2026): member-governance views and
    finance-writing views must pass only for the exact titles listed —
    the President/Media Director super-access in
    specific_role_required must not let the President write finance or
    the Media Director govern members.
    """
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped_view(request, *args, **kwargs):
            if request.user.status != 'VERIFIED':
                messages.error(request, 'Your account is pending verification.')
                return redirect('core:home')

            actual_title = canonical_role_title(request.user.role_definition.title) if request.user.role_definition else None
            allowed_titles = {canonical_role_title(title) for title in role_titles}

            if actual_title not in allowed_titles:
                messages.error(request, 'You do not have permission to access this page.')
                return redirect('staff:dashboard')

            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator

def approved_leader_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if request.user.status != 'VERIFIED':
            messages.error(request, 'Your account is pending verification.')
            return redirect('core:home')
        
        if not request.user.is_leader():
            messages.error(request, 'This page is only accessible to leaders.')
            return redirect('staff:dashboard')
        
        return view_func(request, *args, **kwargs)
    return _wrapped_view
