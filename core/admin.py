"""
core/admin.py
Registers all Surplus Food Connect models in Django Admin.
Includes custom admin actions to verify NGOs, reject NGOs (keeping their account),
and delete selected listings.
"""

from django.contrib import admin
from django.urls import reverse
from .models import Claim, Listing, Notification, Profile, Rating
from .utils import notify_user


# ==============================================================================
# 1. PROFILE ADMIN (with Verify NGO and Reject NGO actions)
# ==============================================================================

@admin.action(description='Verify selected NGOs')
def verify_ngos(modeladmin, request, queryset):
    """
    Marks selected NGO profiles as verified=True and notifies each NGO.

    Example:
        Select unverified NGO rows in Django Admin -> Choose 'Verify selected NGOs'.
    """
    ngo_profiles = list(queryset.filter(role='ngo').select_related('user'))
    updated_count = queryset.filter(role='ngo').update(verified=True)
    for profile in ngo_profiles:
        notify_user(
            profile.user,
            'Your NGO account has been verified! You can now browse and claim nearby food.',
            link=reverse('ngo_dashboard'),
        )
    modeladmin.message_user(
        request,
        f"{updated_count} NGO profile(s) verified successfully.",
    )


@admin.action(description='Reject selected NGOs (set verified=False only)')
def reject_ngos(modeladmin, request, queryset):
    """
    Marks selected NGO profiles as verified=False without deleting their User account,
    and notifies each NGO.

    Example:
        Select NGO rows in Django Admin -> Choose 'Reject selected NGOs'.
    """
    ngo_profiles = list(queryset.filter(role='ngo').select_related('user'))
    updated_count = queryset.filter(role='ngo').update(verified=False)
    for profile in ngo_profiles:
        notify_user(
            profile.user,
            'Your NGO verification status was set to unverified. Please contact admin for details.',
            link=reverse('ngo_dashboard'),
        )
    modeladmin.message_user(
        request,
        f"{updated_count} NGO profile(s) set to unverified (accounts kept).",
    )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('organization_name', 'user', 'role', 'phone', 'verified')
    list_filter = ('role', 'verified')
    search_fields = ('organization_name', 'user__username', 'user__email', 'phone')
    actions = [verify_ngos, reject_ngos]


# ==============================================================================
# 2. LISTING ADMIN (with Delete selected listings action)
# ==============================================================================

@admin.action(description='Delete selected listings')
def delete_selected_listings(modeladmin, request, queryset):
    """
    Deletes the checked Listing rows from the database.

    Example:
        Select spam or test listings in Django Admin -> Choose 'Delete selected listings'.
    """
    deleted_count, _ = queryset.delete()
    modeladmin.message_user(
        request,
        f"Deleted {deleted_count} listing record(s).",
    )


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = (
        'food_name',
        'food_type',
        'donor',
        'servings',
        'status',
        'expires_at',
        'pickup_code',
        'created_at',
    )
    list_filter = ('status', 'food_type', 'created_at')
    search_fields = ('food_name', 'donor__username', 'address', 'pickup_code')
    actions = [delete_selected_listings]


# ==============================================================================
# 3. CLAIM ADMIN
# ==============================================================================

@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    list_display = ('listing', 'ngo', 'claimed_at', 'collected_at')
    list_filter = ('claimed_at', 'collected_at')
    search_fields = ('listing__food_name', 'ngo__username')


# ==============================================================================
# 4. RATING ADMIN
# ==============================================================================

@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ('claim', 'rater', 'ratee', 'score', 'created_at')
    list_filter = ('score', 'created_at')
    search_fields = ('rater__username', 'ratee__username', 'comment')


# ==============================================================================
# 5. NOTIFICATION ADMIN
# ==============================================================================

@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('user', 'message', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('user__username', 'message')
