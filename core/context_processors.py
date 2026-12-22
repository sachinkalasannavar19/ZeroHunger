"""
core/context_processors.py
Adds small shared template context values used in the sidebar layout.
"""

from .models import Listing, Profile


def admin_pending_ngos_count(request):
    """
    Provides pending_ngos_count and pending_food_count to templates for staff/superuser
    accounts so the sidebar Admin and Food Reviews badges stay up to date on every page.
    """
    user = getattr(request, 'user', None)
    if user and user.is_authenticated and (user.is_staff or user.is_superuser):
        return {
            'pending_ngos_count': Profile.objects.filter(role='ngo', approval_status='pending').count(),
            'pending_food_count': Listing.objects.filter(status='pending_review').count(),
        }
    return {}
