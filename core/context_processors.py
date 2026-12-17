"""
core/context_processors.py
Adds small shared template context values used in the sidebar layout.
"""

from .models import Profile


def admin_pending_ngos_count(request):
    """
    Provides pending_ngos_count to templates for staff/superuser accounts so
    the sidebar Admin badge stays up to date on every page.
    """
    user = getattr(request, 'user', None)
    if user and user.is_authenticated and (user.is_staff or user.is_superuser):
        count = Profile.objects.filter(role='ngo', approval_status='pending').count()
        return {'pending_ngos_count': count}
    return {}
