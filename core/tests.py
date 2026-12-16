"""
core/tests.py
Short, focused unit tests for core business rules and utilities.
"""

from datetime import timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from .models import Listing
from .utils import haversine_distance_km


class HaversineDistanceTests(TestCase):
    """
    Tests for the Haversine distance calculation in core/utils.py.
    """

    def test_bengaluru_to_mysuru_distance(self):
        """
        Known cities test: Bengaluru (12.9716, 77.5946) to Mysuru (12.2958, 76.6394)
        is roughly 128 km in a straight line.
        """
        distance = haversine_distance_km(12.9716, 77.5946, 12.2958, 76.6394)
        self.assertGreater(distance, 125.0)
        self.assertLess(distance, 130.0)

    def test_same_location_is_zero(self):
        """
        Distance from a point to itself must be 0.0 km.
        """
        distance = haversine_distance_km(15.3692, 76.0044, 15.3692, 76.0044)
        self.assertEqual(distance, 0.0)


class ListingHelperTests(TestCase):
    """
    Tests for Listing helper methods: pickup_code, is_expired, display_status, can_modify.
    """

    def setUp(self):
        self.donor = User.objects.create_user(username='donor1', password='testpass123')
        self.other_user = User.objects.create_user(username='other1', password='testpass123')

    def test_pickup_code_auto_generated_and_expiry_helpers(self):
        """
        A new listing gets a 6-digit pickup_code and respects expiry and owner checks.
        """
        future_time = timezone.now() + timedelta(hours=2)
        listing = Listing.objects.create(
            donor=self.donor,
            food_name='Veg Pulao',
            food_type='Biryani/Pulao',
            quantity_text='20 plates',
            servings=20,
            address='GEC Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=future_time,
        )

        # Pickup code should be 6 digits.
        self.assertEqual(len(listing.pickup_code), 6)
        self.assertTrue(listing.pickup_code.isdigit())

        # Unexpired available listing can be modified only by its donor.
        self.assertFalse(listing.is_expired())
        self.assertEqual(listing.display_status(), 'available')
        self.assertTrue(listing.can_modify(self.donor))
        self.assertFalse(listing.can_modify(self.other_user))

        # Once expired, display_status shows 'expired' and donor cannot modify it.
        listing.expires_at = timezone.now() - timedelta(minutes=5)
        listing.save()
        self.assertTrue(listing.is_expired())
        self.assertEqual(listing.display_status(), 'expired')
        self.assertFalse(listing.can_modify(self.donor))
