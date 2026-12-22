"""
core/models.py
Database tables (models) for Surplus Food Connect.
Defines Profile, Listing, Claim, Rating, and Notification, plus simple helper methods on Listing.
"""

import random
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg
from django.utils import timezone


# ==============================================================================
# CHOICE LISTS (kept at the top so they are easy to read and update)
# ==============================================================================

ROLE_CHOICES = [
    ('donor', 'Donor'),
    ('ngo', 'NGO'),
]

APPROVAL_STATUS_CHOICES = [
    ('pending', 'Pending'),
    ('approved', 'Approved'),
    ('rejected', 'Rejected'),
]

FOOD_TYPE_CHOICES = [
    ('Cooked Meals', 'Cooked Meals'),
    ('Biryani/Pulao', 'Biryani/Pulao'),
    ('Roti/Chapati and Sabzi', 'Roti/Chapati and Sabzi'),
    ('Breakfast Items', 'Breakfast Items'),
    ('Snacks and Bakery', 'Snacks and Bakery'),
    ('Sweets and Desserts', 'Sweets and Desserts'),
    ('Fruits and Vegetables', 'Fruits and Vegetables'),
    ('Packaged/Dry Ration', 'Packaged/Dry Ration'),
    ('Other', 'Other'),
]

STATUS_CHOICES = [
    ('pending_review', 'Pending Review'),
    ('available', 'Available'),
    ('rejected', 'Rejected'),
    ('claimed', 'Claimed'),
    ('collected', 'Collected'),
    ('cancelled', 'Cancelled'),
    ('expired', 'Expired'),
]


# ==============================================================================
# 1. PROFILE MODEL (extends Django's built-in User with role and location)
# ==============================================================================

class Profile(models.Model):
    """
    Stores extra details for each User: whether they are a Donor or an NGO,
    their organization name, phone, saved map location, and verification status.

    Example:
        >>> profile.organization_name
        'GEC Talakal Hostel Mess'
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    organization_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    address = models.TextField(blank=True, default='')
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    # Donors are verified on signup; NGOs start False until approved in Django admin.
    verified = models.BooleanField(default=False)
    # Tracks pending / approved / rejected explicitly for the in-site Admin NGO page.
    approval_status = models.CharField(
        max_length=10,
        choices=APPROVAL_STATUS_CHOICES,
        default='pending',
    )

    def average_rating(self):
        """
        Returns the rounded average score (1 decimal place) of ratings received by
        this user, or None if they have not been rated yet.

        Example:
            >>> profile.average_rating()
            4.5
        """
        avg = self.user.ratings_received.aggregate(avg=Avg('score'))['avg']
        return round(avg, 1) if avg is not None else None

    def rating_count(self):
        """
        Returns the total number of ratings received by this user.
        """
        return self.user.ratings_received.count()

    def __str__(self):
        return f"{self.organization_name} ({self.get_role_display()})"


# ==============================================================================
# 2. LISTING MODEL (a surplus food post created by a verified Donor)
# ==============================================================================

def generate_pickup_code():
    """
    Generates a random 4-digit pickup code string when a listing is claimed.

    Example:
        >>> code = generate_pickup_code()
        >>> len(code)
        4
    """
    return str(random.randint(1000, 9999))


class Listing(models.Model):
    """
    Represents one surplus food donation posted by a Donor.

    Example:
        >>> listing.food_name
        'Veg Biryani'
    """

    donor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='listings',
    )
    food_name = models.CharField(max_length=150)
    food_type = models.CharField(max_length=50, choices=FOOD_TYPE_CHOICES)
    description = models.TextField(blank=True, default='')
    quantity_text = models.CharField(
        max_length=100,
        help_text='Example: 25 plates or 3 large trays',
    )
    servings = models.PositiveIntegerField(default=1)
    address = models.TextField()
    lat = models.FloatField()
    lng = models.FloatField()
    expires_at = models.DateTimeField()
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending_review',
    )
    # Admin review note (required on rejection) and timestamp when reviewed.
    review_note = models.TextField(blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    photo = models.ImageField(upload_to='listings/', null=True, blank=True)
    pickup_code = models.CharField(max_length=4, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    def is_expired(self):
        """
        Returns True if the current time has passed expires_at, else False.

        Example:
            >>> listing.is_expired()
            False
        """
        return timezone.now() >= self.expires_at

    def is_urgent(self):
        """
        Returns True when the listing is not expired and has less than 1 hour left.

        Example:
            >>> listing.is_urgent()
            True
        """
        if self.is_expired():
            return False
        seconds_left = (self.expires_at - timezone.now()).total_seconds()
        return seconds_left < 3600

    def display_status(self):
        """
        Returns 'expired' if a pending_review or available listing is past its expiry time;
        otherwise returns the saved status.

        Example:
            >>> listing.display_status()
            'available'
        """
        if self.status in ('pending_review', 'available') and self.is_expired():
            return 'expired'
        return self.status

    def time_left_label(self):
        """
        Returns a short human-friendly label showing how much time is left before expiry.

        Example:
            >>> listing.time_left_label()
            '2h 15m left'
        """
        if self.is_expired():
            return 'Expired'

        remaining = self.expires_at - timezone.now()
        total_minutes = int(remaining.total_seconds() // 60)

        if total_minutes < 1:
            return 'Less than 1 min left'

        hours = total_minutes // 60
        minutes = total_minutes % 60

        if hours == 0:
            return f"{minutes} min left"
        if minutes == 0:
            return f"{hours}h left"
        return f"{hours}h {minutes}m left"

    def can_edit(self, user):
        """
        Donors can edit their own listing ONLY while it is pending_review and unexpired.
        Once approved (available), they can only cancel it.
        """
        if user != self.donor:
            return False
        if self.status != 'pending_review':
            return False
        if self.is_expired():
            return False
        return True

    def can_cancel(self, user):
        """
        Donors can cancel their own listing while it is pending_review or available (and unexpired).
        """
        if user != self.donor:
            return False
        if self.status not in ('pending_review', 'available'):
            return False
        if self.is_expired():
            return False
        return True

    def can_modify(self, user):
        """Backwards-compatible alias for can_edit."""
        return self.can_edit(user)

    def __str__(self):
        return f"{self.food_name} ({self.servings} servings) - {self.display_status()}"


# ==============================================================================
# 3. CLAIM MODEL (links one Listing to one NGO)
# ==============================================================================

class Claim(models.Model):
    """
    Records when an NGO claims a Listing and when they collect the food.
    OneToOneField guarantees only one NGO can ever claim a given listing.

    Example:
        >>> claim.listing.food_name
        'Veg Biryani'
    """

    listing = models.OneToOneField(
        Listing,
        on_delete=models.CASCADE,
        related_name='claim',
    )
    ngo = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='claims',
    )
    claimed_at = models.DateTimeField(auto_now_add=True)
    collected_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Claim: {self.listing.food_name} by {self.ngo.username}"


# ==============================================================================
# 4. RATING MODEL (feedback from 1 to 5 stars after a food handoff)
# ==============================================================================

class Rating(models.Model):
    """
    Stores a 1-to-5 star rating and optional comment between a Donor and an NGO.

    Example:
        >>> rating.score
        5
    """

    claim = models.ForeignKey(
        Claim,
        on_delete=models.CASCADE,
        related_name='ratings',
    )
    rater = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='ratings_given',
    )
    ratee = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='ratings_received',
    )
    score = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Prevent the same user from rating the same claim more than once.
        unique_together = ('claim', 'rater')

    def __str__(self):
        return f"{self.rater.username} -> {self.ratee.username}: {self.score}/5"


# ==============================================================================
# 5. NOTIFICATION MODEL (in-app alerts shown under the top-bar bell icon)
# ==============================================================================

class Notification(models.Model):
    """
    Stores an in-app notification message for a User.

    Example:
        >>> notification.is_read
        False
    """

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    message = models.CharField(max_length=255)
    link = models.CharField(max_length=255, blank=True, default='')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        status_label = 'Read' if self.is_read else 'Unread'
        return f"[{status_label}] {self.user.username}: {self.message[:40]}"


class PendingNGO(Profile):
    """
    Proxy model used in Django Admin to show a dedicated 'Pending NGO Approvals' list
    without creating a second database table.

    Example:
        PendingNGO.objects.filter(role='ngo', verified=False)
    """

    class Meta:
        proxy = True
        verbose_name = 'Pending NGO Approval'
        verbose_name_plural = 'Pending NGO Approvals'
