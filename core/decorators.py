"""
core/decorators.py
Custom view decorators for Surplus Food Connect.
Keeps Donors out of NGO pages and NGOs out of Donor pages.
"""

from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect


def role_required(allowed_role):
    """
    Decorator that allows access only to logged-in users whose Profile.role
    matches `allowed_role` ('donor' or 'ngo').

    Example:
        @role_required('donor')
        def donor_dashboard(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            # Step 1: Must be logged in first.
            if not request.user.is_authenticated:
                return redirect('login')

            # Step 2: Staff/superusers without a Profile should go to Django Admin.
            if not hasattr(request.user, 'profile'):
                if request.user.is_staff:
                    return redirect('/admin/')
                messages.error(request, 'Your account does not have a profile yet.')
                return redirect('home')

            # Step 3: Check whether the user's role matches the page's allowed role.
            if request.user.profile.role != allowed_role:
                messages.warning(request, 'You do not have permission to open that page.')
                return redirect('dashboard_redirect')

            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator
