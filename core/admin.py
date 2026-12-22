"""
core/admin.py
Registers all Surplus Food Connect models in Django Admin.
Includes custom admin actions to verify/reject NGOs, a Haversine distance filter
from GEC Talakal, and a dedicated 'Pending NGO Approvals' list.
"""

from django.conf import settings
from django.contrib import admin
from django.urls import reverse
from .models import Claim, Listing, Notification, PendingNGO, Profile, Rating
from .utils import haversine_distance_km, notify_user, review_food_listing, set_profile_approval_status


# ==============================================================================
# 1. CUSTOM FILTER: DISTANCE FROM GEC TALAKAL (USING HAVERSINE)
# ==============================================================================

class DistanceFromCollegeFilter(admin.SimpleListFilter):
    """
    Filters profiles in Django Admin by their Haversine distance from GEC Talakal, Koppal.
    """
    title = 'distance from GEC Talakal'
    parameter_name = 'distance_college'

    def lookups(self, request, model_admin):
        return [
            ('within_5', 'Within 5 km'),
            ('within_10', 'Within 10 km'),
            ('over_10', 'More than 10 km'),
            ('no_pin', 'No map pin saved'),
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if not value:
            return queryset

        if value == 'no_pin':
            return queryset.filter(lat__isnull=True) | queryset.filter(lng__isnull=True)

        matching_ids = []
        for profile in queryset.exclude(lat__isnull=True).exclude(lng__isnull=True):
            dist = haversine_distance_km(
                settings.DEFAULT_MAP_LAT,
                settings.DEFAULT_MAP_LNG,
                profile.lat,
                profile.lng,
            )
            if value == 'within_5' and dist <= 5:
                matching_ids.append(profile.id)
            elif value == 'within_10' and dist <= 10:
                matching_ids.append(profile.id)
            elif value == 'over_10' and dist > 10:
                matching_ids.append(profile.id)

        return queryset.filter(id__in=matching_ids)


# ==============================================================================
# 2. PROFILE ADMIN & PENDING NGO APPROVALS
# ==============================================================================

@admin.action(description='Approve / Verify selected NGOs')
def verify_ngos(modeladmin, request, queryset):
    """
    Marks selected NGO profiles as verified=True and approval_status='approved',
    and notifies each NGO.
    """
    ngo_profiles = list(queryset.filter(role='ngo').select_related('user'))
    for profile in ngo_profiles:
        set_profile_approval_status(profile, 'approved')
        notify_user(
            profile.user,
            'Your NGO account has been verified! You can now browse and claim nearby food.',
            link=reverse('ngo_dashboard'),
        )
    modeladmin.message_user(
        request,
        f"{len(ngo_profiles)} NGO profile(s) verified successfully.",
    )


@admin.action(description='Reject selected NGOs (set verified=False only)')
def reject_ngos(modeladmin, request, queryset):
    """
    Marks selected NGO profiles as rejected (verified=False) without deleting their User account,
    and notifies each NGO.
    """
    ngo_profiles = list(queryset.filter(role='ngo').select_related('user'))
    for profile in ngo_profiles:
        set_profile_approval_status(profile, 'rejected')
        notify_user(
            profile.user,
            'Your NGO verification status was set to rejected. Please contact admin for details.',
            link=reverse('ngo_dashboard'),
        )
    modeladmin.message_user(
        request,
        f"{len(ngo_profiles)} NGO profile(s) set to rejected (accounts kept).",
    )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = (
        'organization_name',
        'user',
        'role',
        'phone',
        'address',
        'location_pin',
        'average_rating_display',
        'date_joined',
        'approval_status',
        'verified',
    )
    list_filter = ('role', 'approval_status', 'verified', DistanceFromCollegeFilter)
    search_fields = (
        'organization_name',
        'user__first_name',
        'user__username',
        'user__email',
        'phone',
        'address',
    )
    actions = [verify_ngos, reject_ngos]

    @admin.display(description='Map Pin')
    def location_pin(self, obj):
        if obj.lat is not None and obj.lng is not None:
            return f"{obj.lat:.4f}, {obj.lng:.4f}"
        return 'Not pinned'

    @admin.display(description='Joined', ordering='user__date_joined')
    def date_joined(self, obj):
        return obj.user.date_joined

    @admin.display(description='Avg Rating')
    def average_rating_display(self, obj):
        avg = obj.average_rating()
        if avg is None:
            return 'No ratings'
        return f"{avg} / 5 ({obj.rating_count()})"


@admin.register(PendingNGO)
class PendingNGOAdmin(admin.ModelAdmin):
    """
    Dedicated Admin view showing only unverified NGOs waiting for approval.
    """
    list_display = (
        'organization_name',
        'phone',
        'address',
        'location_pin',
        'average_rating_display',
        'date_joined',
        'verified',
    )
    list_filter = (DistanceFromCollegeFilter,)
    search_fields = (
        'organization_name',
        'user__first_name',
        'user__email',
        'phone',
        'address',
    )
    actions = [verify_ngos, reject_ngos]

    def get_queryset(self, request):
        return super().get_queryset(request).filter(role='ngo', verified=False)

    @admin.display(description='Map Pin')
    def location_pin(self, obj):
        if obj.lat is not None and obj.lng is not None:
            return f"{obj.lat:.4f}, {obj.lng:.4f}"
        return 'Not pinned'

    @admin.display(description='Joined', ordering='user__date_joined')
    def date_joined(self, obj):
        return obj.user.date_joined

    @admin.display(description='Avg Rating')
    def average_rating_display(self, obj):
        avg = obj.average_rating()
        if avg is None:
            return 'No ratings'
        return f"{avg} / 5 ({obj.rating_count()})"


# ==============================================================================
# 3. LISTING ADMIN (with Delete selected listings action)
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


@admin.action(description='Approve selected listings')
def approve_selected_listings(modeladmin, request, queryset):
    """
    Approves checked pending_review listings via the shared review_food_listing helper.
    """
    approved_count = 0
    for listing in queryset:
        ok, _, _ = review_food_listing(listing.id, 'approve')
        if ok:
            approved_count += 1
    modeladmin.message_user(
        request,
        f"Approved {approved_count} listing(s) and notified nearby NGOs.",
    )


@admin.action(description='Reject selected listings')
def reject_selected_listings(modeladmin, request, queryset):
    """
    Rejects checked pending_review listings via the shared review_food_listing helper.
    """
    rejected_count = 0
    for listing in queryset:
        ok, _, _ = review_food_listing(
            listing.id,
            'reject',
            reason='Rejected by admin via Django Admin.',
        )
        if ok:
            rejected_count += 1
    modeladmin.message_user(
        request,
        f"Rejected {rejected_count} listing(s) and notified donors.",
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
        'reviewed_at',
        'pickup_code',
        'created_at',
    )
    list_filter = ('status', 'food_type', 'created_at')
    search_fields = ('food_name', 'donor__username', 'address', 'pickup_code')
    actions = [approve_selected_listings, reject_selected_listings, delete_selected_listings]


# ==============================================================================
# 4. CLAIM, RATING & NOTIFICATION ADMIN
# ==============================================================================

@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    list_display = ('listing', 'ngo', 'claimed_at', 'collected_at')
    list_filter = ('claimed_at', 'collected_at')
    search_fields = ('listing__food_name', 'ngo__username')


class LowRatingFilter(admin.SimpleListFilter):
    """
    Filters Rating rows in Django Admin so admins can quickly inspect low ratings (1-2 stars).
    """
    title = 'rating level'
    parameter_name = 'rating_level'

    def lookups(self, request, model_admin):
        return [
            ('low', 'Low ratings (1-2 stars)'),
            ('mid', 'Average (3 stars)'),
            ('high', 'High ratings (4-5 stars)'),
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value == 'low':
            return queryset.filter(score__lte=2)
        if value == 'mid':
            return queryset.filter(score=3)
        if value == 'high':
            return queryset.filter(score__gte=4)
        return queryset


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ('claim', 'rater', 'ratee', 'score', 'comment', 'created_at')
    list_filter = (LowRatingFilter, 'score', 'created_at')
    search_fields = ('rater__username', 'ratee__username', 'comment')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('user', 'message', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('user__username', 'message')
