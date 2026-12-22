"""
core/utils.py
Shared helper functions for Surplus Food Connect.
Contains the Haversine formula to calculate straight-line distance between two map pins.
"""

import math


def haversine_distance_km(lat1, lng1, lat2, lng2):
    """
    Calculates the straight-line distance (in kilometres) between two GPS points
    on Earth using the Haversine formula.

    Example:
        >>> round(haversine_distance_km(12.9716, 77.5946, 12.2958, 76.6394), 1)
        127.9
    """
    # Step 1: Average radius of the Earth in kilometres.
    earth_radius_km = 6371.0

    # Step 2: Convert all latitude and longitude values from degrees to radians,
    # because Python's math.sin and math.cos functions expect radians.
    lat1_rad = math.radians(lat1)
    lng1_rad = math.radians(lng1)
    lat2_rad = math.radians(lat2)
    lng2_rad = math.radians(lng2)

    # Step 3: Find the difference in latitude and longitude (in radians).
    delta_lat = lat2_rad - lat1_rad
    delta_lng = lng2_rad - lng1_rad

    # Step 4: Apply the Haversine formula to find the square of half the chord length.
    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * (math.sin(delta_lng / 2) ** 2)
    )

    # Step 5: Compute the central angle (in radians) between the two points.
    central_angle = 2 * math.asin(math.sqrt(a))

    # Step 6: Multiply the central angle by Earth's radius to get distance in km.
    distance_km = earth_radius_km * central_angle
    return distance_km


import logging
from django.conf import settings
from django.core.mail import send_mail
from .models import Notification

logger = logging.getLogger(__name__)


def notify_user(user, message, link=''):
    """
    Creates an in-app Notification row for the given user.

    Example:
        >>> notify_user(user, 'New food nearby!', '/ngo/dashboard/')
    """
    Notification.objects.create(
        user=user,
        message=message,
        link=link,
    )


def set_profile_approval_status(profile, status):
    """
    Updates Profile.approval_status and keeps Profile.verified in sync from one place.
    Used by both the in-site /manage/ngos/ page and Django Admin actions.

    Example:
        >>> set_profile_approval_status(ngo_profile, 'approved')
    """
    if status not in ('pending', 'approved', 'rejected'):
        raise ValueError(f"Unsupported approval status: {status}")
    profile.approval_status = status
    profile.verified = (status == 'approved')
    profile.save(update_fields=['approval_status', 'verified'])


def send_safe_email(subject, message, recipient_list):
    """
    Sends an email using Django's configured EMAIL_BACKEND.
    Catches and logs any error so a failed email never crashes a web page.

    Example:
        >>> send_safe_email('Food Claimed', 'Your food was claimed.', ['donor@example.com'])
    """
    clean_recipients = [email for email in recipient_list if email]
    if not clean_recipients:
        return False

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=clean_recipients,
            fail_silently=False,
        )
        return True
    except Exception:
        logger.exception('Failed to send email "%s" to %s', subject, clean_recipients)
        return False


def notify_nearby_ngos_for_listing(listing, send_email=True):
    """
    Notifies (and optionally emails) all verified NGOs within DEFAULT_RADIUS_KM (5 km)
    that have a saved map location about an available listing.

    Example:
        >>> notify_nearby_ngos_for_listing(listing)
    """
    from .models import Profile

    nearby_ngos = Profile.objects.filter(
        role='ngo',
        verified=True,
        lat__isnull=False,
        lng__isnull=False,
    ).select_related('user')

    recipient_emails = []
    for ngo_profile in nearby_ngos:
        distance = haversine_distance_km(
            listing.lat,
            listing.lng,
            ngo_profile.lat,
            ngo_profile.lng,
        )
        if distance <= settings.DEFAULT_RADIUS_KM:
            notify_user(
                ngo_profile.user,
                f"Available food nearby ({round(distance, 1)} km): {listing.food_name} ({listing.servings} servings).",
                link='/ngo/dashboard/',
            )
            if ngo_profile.user.email:
                recipient_emails.append(ngo_profile.user.email)

    if send_email and recipient_emails:
        send_safe_email(
            subject=f"New Surplus Food Nearby: {listing.food_name}",
            message=(
                f"{listing.donor.profile.organization_name} posted {listing.food_name} "
                f"({listing.servings} servings, {listing.quantity_text}) at {listing.address}.\n"
                f"Log in to Surplus Food Connect to view and claim it before {listing.expires_at}."
            ),
            recipient_list=recipient_emails,
        )


def calculate_urgency_score(listing, distance_km):
    """
    Computes a priority score combining time left, distance, and servings.
    Higher score = shown higher in the NGO Available Food list.

    Formula:
        time_urgency = max(0, 6 - hours_left)
        score = (time_urgency * weight_time) + (servings * weight_servings) - (distance_km * weight_distance)

    Example:
        >>> calculate_urgency_score(listing, 2.0)
        20.5
    """
    from django.utils import timezone

    seconds_left = (listing.expires_at - timezone.now()).total_seconds()
    hours_left = max(0.0, seconds_left / 3600.0)
    time_urgency = max(0.0, 6.0 - hours_left)

    weights = settings.URGENCY_WEIGHTS
    score = (
        (time_urgency * weights['time_left'])
        + (listing.servings * weights['servings'])
        - (distance_km * weights['distance'])
    )
    return round(score, 2)


def notify_staff_new_food(listing):
    """
    Sends an in-app notification to all active staff/superuser accounts when a
    donor posts new food waiting for admin review.
    """
    from django.contrib.auth.models import User
    from django.db.models import Q

    staff_users = User.objects.filter(is_active=True).filter(
        Q(is_staff=True) | Q(is_superuser=True)
    ).distinct()
    for staff_user in staff_users:
        notify_user(
            staff_user,
            f"New food waiting for review: {listing.food_name} ({listing.servings} servings).",
            link='/manage/food/',
        )


def review_food_listing(listing_id, action, reason=''):
    """
    Shared helper used by both /manage/food/ and Django Admin actions to approve
    or reject a pending_review listing atomically.

    Returns (success: bool, result_code: str, listing_or_none).
    """
    from django.db import transaction
    from django.utils import timezone
    from .models import Listing

    clean_action = (action or '').strip().lower()
    clean_reason = (reason or '').strip()

    if clean_action == 'reject' and not clean_reason:
        return False, 'reason_required', None

    with transaction.atomic():
        # Lock the row so two admins cannot approve or reject the same listing twice.
        listing = (
            Listing.objects.select_for_update()
            .select_related('donor', 'donor__profile')
            .filter(id=listing_id)
            .first()
        )
        if listing is None:
            return False, 'not_found', None

        if listing.status != 'pending_review':
            return False, 'already_reviewed', listing

        if clean_action == 'approve':
            if listing.is_expired():
                listing.status = 'expired'
                listing.save(update_fields=['status'])
                return False, 'expired', listing

            donor_profile = getattr(listing.donor, 'profile', None)
            if not donor_profile or not donor_profile.verified:
                return False, 'donor_unverified', listing

            updated = Listing.objects.filter(id=listing.id, status='pending_review').update(
                status='available',
                reviewed_at=timezone.now(),
                review_note='',
            )
            if updated == 0:
                return False, 'already_reviewed', listing

            listing.refresh_from_db()
        elif clean_action == 'reject':
            updated = Listing.objects.filter(id=listing.id, status='pending_review').update(
                status='rejected',
                reviewed_at=timezone.now(),
                review_note=clean_reason,
            )
            if updated == 0:
                return False, 'already_reviewed', listing

            listing.refresh_from_db()
        else:
            return False, 'invalid_action', listing

    # Send notifications/emails outside the database lock.
    if clean_action == 'approve':
        notify_user(
            listing.donor,
            f"Your food listing '{listing.food_name}' was approved and is now visible to nearby NGOs.",
            link=f"/donor/donations/{listing.id}/",
        )
        notify_nearby_ngos_for_listing(listing, send_email=True)
        return True, 'approved', listing

    notify_user(
        listing.donor,
        f"Your food listing '{listing.food_name}' was rejected: {clean_reason}",
        link=f"/donor/donations/{listing.id}/",
    )
    return True, 'rejected', listing
