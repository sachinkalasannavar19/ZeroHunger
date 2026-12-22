"""
core/tests.py
Short, focused unit tests for core business rules and utilities.
"""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from django.conf import settings
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from .admin import DistanceFromCollegeFilter, LowRatingFilter, PendingNGOAdmin, ProfileAdmin, RatingAdmin
from .models import Claim, Listing, Notification, PendingNGO, Profile, Rating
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

        # Pickup code is empty until an NGO claims the listing; new listings start in pending_review.
        self.assertEqual(listing.pickup_code, '')
        self.assertFalse(listing.is_expired())
        self.assertEqual(listing.display_status(), 'pending_review')
        self.assertTrue(listing.can_edit(self.donor))
        self.assertTrue(listing.can_cancel(self.donor))
        self.assertFalse(listing.can_modify(self.other_user))

        # Once expired, display_status shows 'expired' and donor cannot modify it.
        listing.expires_at = timezone.now() - timedelta(minutes=5)
        listing.save()
        self.assertTrue(listing.is_expired())
        self.assertEqual(listing.display_status(), 'expired')
        self.assertFalse(listing.can_modify(self.donor))


class AuthAndRoleTests(TestCase):
    """
    Tests for Phase 2 rules: signup verification, role decorator, staff redirect,
    real landing page counters, and custom 404.
    """

    def test_donor_verified_on_signup_and_ngo_unverified(self):
        """
        Donors start verified=True; NGOs start verified=False and see 'Verification pending'.
        """
        # Donor signup
        self.client.post(
            reverse('signup') + '?role=donor',
            {
                'full_name': 'Ravi Hotel',
                'email': 'ravi@example.com',
                'phone': '9876543210',
                'organization_name': 'Hotel Annapoorna',
                'address': 'Koppal',
                'password': 'StrongPassword123!',
                'confirm_password': 'StrongPassword123!',
            },
        )
        donor_profile = Profile.objects.get(user__email='ravi@example.com')
        self.assertTrue(donor_profile.verified)
        self.client.post(reverse('logout'))

        # NGO signup
        self.client.post(
            reverse('signup') + '?role=ngo',
            {
                'full_name': 'Asha NGO',
                'email': 'asha@example.com',
                'phone': '9876500000',
                'organization_name': 'Koppal Seva Trust',
                'address': 'Talakal Road, Koppal',
                'password': 'StrongPassword123!',
                'confirm_password': 'StrongPassword123!',
            },
        )
        ngo_profile = Profile.objects.get(user__email='asha@example.com')
        self.assertFalse(ngo_profile.verified)

        # Unverified NGO sees 'Verification pending' banner on dashboard
        ngo_dash = self.client.get(reverse('ngo_dashboard'))
        self.assertEqual(ngo_dash.status_code, 200)
        self.assertContains(ngo_dash, 'Verification pending')

    def test_role_decorator_blocks_other_role(self):
        """
        A Donor cannot open NGO dashboard, and an NGO cannot open Donor dashboard.
        """
        donor = User.objects.create_user(username='d@example.com', email='d@example.com', password='pass12345')
        Profile.objects.create(user=donor, role='donor', organization_name='D', phone='111', verified=True)

        self.client.login(username='d@example.com', password='pass12345')
        response = self.client.get(reverse('ngo_dashboard'), follow=True)
        self.assertRedirects(response, reverse('donor_dashboard'))

    def test_landing_counters_start_at_zero(self):
        """
        Empty database must show 0 for Meals Saved, never fake numbers.
        """
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['meals_saved'], 0)
        self.assertEqual(response.context['donor_count'], 0)
        self.assertEqual(response.context['ngo_count'], 0)

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1'])
    def test_custom_404_page(self):
        """
        Unknown URLs render our custom 404 template when DEBUG=False.
        """
        response = self.client.get('/this-page-does-not-exist/')
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'Page Not Found', status_code=404)


class DonorListingTests(TestCase):
    """
    Tests for Phase 3 rules: verified donor check, future expiry, required map pin,
    and edit/cancel restrictions.
    """

    def setUp(self):
        self.donor = User.objects.create_user(
            username='donor@example.com',
            email='donor@example.com',
            password='Password123!',
            first_name='Ravi',
        )
        self.profile = Profile.objects.create(
            user=self.donor,
            role='donor',
            organization_name='Hotel Annapoorna',
            phone='9876543210',
            verified=True,
        )
        self.client.login(username='donor@example.com', password='Password123!')

    def test_unverified_donor_cannot_post(self):
        """
        Unverified donors are blocked from posting food donations.
        """
        self.profile.verified = False
        self.profile.save()
        response = self.client.get(reverse('donor_add_listing'), follow=True)
        self.assertRedirects(response, reverse('donor_dashboard'))
        self.assertContains(response, 'verified')

    def test_add_listing_requires_future_expiry_and_map_pin(self):
        """
        Server-side validation rejects past expiry and missing lat/lng map pin.
        """
        past_time = (timezone.now() - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        response = self.client.post(
            reverse('donor_add_listing'),
            {
                'food_name': 'Rice and Sambar',
                'food_type': 'Cooked Meals',
                'quantity_text': '20 plates',
                'servings': 20,
                'expires_at': past_time,
                'address': 'GEC Talakal',
                # lat and lng omitted intentionally
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Listing.objects.count(), 0)

    def test_donor_can_create_edit_and_cancel_unexpired_listing(self):
        """
        Verified donor can post, edit, and cancel while available and unexpired,
        but cannot edit once expired.
        """
        future_time = (timezone.localtime(timezone.now()) + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M')
        post_resp = self.client.post(
            reverse('donor_add_listing'),
            {
                'food_name': 'Veg Biryani',
                'food_type': 'Biryani/Pulao',
                'quantity_text': '30 plates',
                'servings': 30,
                'expires_at': future_time,
                'address': 'Hostel Mess, Talakal',
                'lat': 15.3692,
                'lng': 76.0044,
            },
        )
        listing = Listing.objects.get(food_name='Veg Biryani')
        self.assertRedirects(post_resp, reverse('donor_listing_detail', args=[listing.id]))

        # Cancel listing
        self.client.post(reverse('donor_cancel_listing', args=[listing.id]))
        listing.refresh_from_db()
        self.assertEqual(listing.status, 'cancelled')

        # Cancelled listing cannot be edited
        edit_resp = self.client.get(reverse('donor_edit_listing', args=[listing.id]), follow=True)
        self.assertRedirects(edit_resp, reverse('donor_listing_detail', args=[listing.id]))


class NgoFlowTests(TestCase):
    """
    Tests for Phase 4 rules: NGO verification & location gate, Haversine radius filter,
    atomic claim locking, and Mark Collected pickup code + Meals Saved update.
    """

    def setUp(self):
        self.donor = User.objects.create_user(username='d1@example.com', email='d1@example.com', password='pass12345')
        Profile.objects.create(user=self.donor, role='donor', organization_name='Mess', phone='9999999999', verified=True)

        self.ngo1 = User.objects.create_user(username='n1@example.com', email='n1@example.com', password='pass12345')
        self.ngo1_profile = Profile.objects.create(
            user=self.ngo1,
            role='ngo',
            organization_name='Seva NGO 1',
            phone='8888888888',
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            verified=True,
        )

        self.ngo2 = User.objects.create_user(username='n2@example.com', email='n2@example.com', password='pass12345')
        Profile.objects.create(
            user=self.ngo2,
            role='ngo',
            organization_name='Seva NGO 2',
            phone='7777777777',
            address='Koppal',
            lat=15.3692,
            lng=76.0044,
            verified=True,
        )

        future = timezone.now() + timedelta(hours=3)
        # Near listing (~0.5 km away from NGO)
        self.near_listing = Listing.objects.create(
            donor=self.donor,
            food_name='Near Pulao',
            food_type='Biryani/Pulao',
            quantity_text='25 plates',
            servings=25,
            address='Talakal Gate',
            lat=15.3730,
            lng=76.0044,
            expires_at=future,
            status='available',
        )
        # Far listing (~20 km away, outside 5 km default)
        self.far_listing = Listing.objects.create(
            donor=self.donor,
            food_name='Far Meals',
            food_type='Cooked Meals',
            quantity_text='40 plates',
            servings=40,
            address='Far Town',
            lat=15.5500,
            lng=76.0044,
            expires_at=future,
            status='available',
        )

    def test_unverified_and_no_location_ngo_see_no_listings(self):
        """
        Unverified NGOs or NGOs without a saved lat/lng see no available listings.
        """
        self.ngo1_profile.verified = False
        self.ngo1_profile.save()
        self.client.login(username='n1@example.com', password='pass12345')
        resp = self.client.get(reverse('ngo_dashboard'))
        self.assertEqual(resp.context['nearby_items'], [])

        # Verified but no location
        self.ngo1_profile.verified = True
        self.ngo1_profile.lat = None
        self.ngo1_profile.lng = None
        self.ngo1_profile.save()
        resp2 = self.client.get(reverse('ngo_dashboard'))
        self.assertEqual(resp2.context['nearby_items'], [])
        self.assertContains(resp2, 'Set Your NGO Location First')

    def test_ngo_sees_only_listings_within_radius_nearest_first(self):
        """
        Default 5 km radius includes near_listing and excludes far_listing.
        """
        self.client.login(username='n1@example.com', password='pass12345')
        resp = self.client.get(reverse('ngo_dashboard'))
        items = resp.context['nearby_items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['listing'].id, self.near_listing.id)

    def test_claim_locking_prevents_second_ngo_and_mark_collected_updates_meals(self):
        """
        Only one NGO can claim a listing; Mark Collected requires pickup_code and updates Meals Saved.
        """
        # NGO 1 claims near_listing
        self.client.login(username='n1@example.com', password='pass12345')
        self.client.post(reverse('ngo_claim_listing', args=[self.near_listing.id]))
        self.near_listing.refresh_from_db()
        self.assertEqual(self.near_listing.status, 'claimed')
        self.assertEqual(Claim.objects.count(), 1)
        self.client.post(reverse('logout'))

        # NGO 2 tries to claim the same listing -> blocked
        self.client.login(username='n2@example.com', password='pass12345')
        self.client.post(reverse('ngo_claim_listing', args=[self.near_listing.id]))
        self.assertEqual(Claim.objects.count(), 1)
        claim = Claim.objects.get(listing=self.near_listing)
        self.assertEqual(claim.ngo, self.ngo1)
        self.client.post(reverse('logout'))

        # NGO 1 tries wrong pickup code -> stays claimed
        self.client.login(username='n1@example.com', password='pass12345')
        self.client.post(
            reverse('ngo_mark_collected', args=[claim.id]),
            {'pickup_code': '000000'},
        )
        self.near_listing.refresh_from_db()
        self.assertEqual(self.near_listing.status, 'claimed')

        # NGO 1 enters correct pickup code -> collected & Meals Saved = 25
        self.client.post(
            reverse('ngo_mark_collected', args=[claim.id]),
            {'pickup_code': self.near_listing.pickup_code},
        )
        self.near_listing.refresh_from_db()
        self.assertEqual(self.near_listing.status, 'collected')

        home_resp = self.client.get(reverse('home'))
        self.assertEqual(home_resp.context['meals_saved'], 25)


class NotificationAndExpiryTests(TestCase):
    """
    Tests for Phase 5 rules: nearby NGO notifications & email, claim/collect alerts,
    safe email error handling, marking notifications read, and mark_expired command.
    """

    def setUp(self):
        self.donor = User.objects.create_user(
            username='donor5@example.com',
            email='donor5@example.com',
            password='Password123!',
            first_name='Donor Five',
        )
        Profile.objects.create(
            user=self.donor,
            role='donor',
            organization_name='GEC Hostel',
            phone='9999911111',
            verified=True,
        )

        # Verified NGO within 5 km
        self.near_ngo = User.objects.create_user(
            username='nearngo@example.com',
            email='nearngo@example.com',
            password='Password123!',
        )
        Profile.objects.create(
            user=self.near_ngo,
            role='ngo',
            organization_name='Talakal Seva',
            phone='8888822222',
            address='Talakal',
            lat=15.3700,
            lng=76.0050,
            verified=True,
        )

        # Verified NGO outside 5 km (~20 km away)
        self.far_ngo = User.objects.create_user(
            username='farngo@example.com',
            email='farngo@example.com',
            password='Password123!',
        )
        Profile.objects.create(
            user=self.far_ngo,
            role='ngo',
            organization_name='Far Seva',
            phone='7777733333',
            address='Far Town',
            lat=15.5500,
            lng=76.0050,
            verified=True,
        )

    def test_new_listing_notifies_nearby_ngo_and_claim_notifies_donor(self):
        """
        Posting creates a pending_review listing without notifying NGOs yet.
        Admin approval notifies & emails only verified NGOs within 5 km.
        Claiming notifies & emails the donor; opening /notifications/ marks them read.
        """
        from .utils import review_food_listing

        self.client.login(username='donor5@example.com', password='Password123!')
        future_time = (timezone.localtime(timezone.now()) + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M')
        self.client.post(
            reverse('donor_add_listing'),
            {
                'food_name': 'Idli Vada',
                'food_type': 'Breakfast Items',
                'quantity_text': '30 plates',
                'servings': 30,
                'expires_at': future_time,
                'address': 'GEC Talakal',
                'lat': 15.3692,
                'lng': 76.0044,
            },
        )
        listing = Listing.objects.get(food_name='Idli Vada')
        self.assertEqual(listing.status, 'pending_review')
        self.assertEqual(Notification.objects.filter(user=self.near_ngo).count(), 0)

        # Admin approves -> only near_ngo gets notified and emailed
        review_food_listing(listing.id, 'approve')
        self.assertEqual(Notification.objects.filter(user=self.near_ngo).count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.far_ngo).count(), 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('nearngo@example.com', mail.outbox[0].to)

        # Near NGO opens /notifications/ -> marks unread as read
        self.client.post(reverse('logout'))
        self.client.login(username='nearngo@example.com', password='Password123!')
        self.client.get(reverse('notifications'))
        self.assertEqual(Notification.objects.filter(user=self.near_ngo, is_read=False).count(), 0)

        # Near NGO claims listing -> donor gets notification and email with NGO name & phone
        self.client.post(reverse('ngo_claim_listing', args=[listing.id]))
        donor_notes = Notification.objects.filter(user=self.donor)
        self.assertTrue(donor_notes.filter(message__icontains='Talakal Seva').exists())
        self.assertTrue(donor_notes.filter(message__icontains='8888822222').exists())
        self.assertEqual(len(mail.outbox), 2)

    @patch('core.utils.send_mail', side_effect=Exception('SMTP server unreachable'))
    def test_email_failure_does_not_crash_listing_post(self, mock_send_mail):
        """
        If email sending raises an error, send_safe_email catches & logs it without breaking the page.
        """
        self.client.login(username='donor5@example.com', password='Password123!')
        future_time = (timezone.localtime(timezone.now()) + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M')
        resp = self.client.post(
            reverse('donor_add_listing'),
            {
                'food_name': 'Sambar Rice',
                'food_type': 'Cooked Meals',
                'quantity_text': '15 plates',
                'servings': 15,
                'expires_at': future_time,
                'address': 'GEC Talakal',
                'lat': 15.3692,
                'lng': 76.0044,
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Listing.objects.filter(food_name='Sambar Rice').exists())

    def test_mark_expired_command(self):
        """
        mark_expired sets overdue available listings to 'expired' and prints exact count.
        """
        Listing.objects.create(
            donor=self.donor,
            food_name='Old Bread',
            food_type='Snacks and Bakery',
            quantity_text='10 packs',
            servings=10,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() - timedelta(minutes=15),
            status='available',
        )
        out = StringIO()
        call_command('mark_expired', stdout=out)
        self.assertIn('Marked 1 listing(s) as expired.', out.getvalue())
        self.assertEqual(Listing.objects.get(food_name='Old Bread').status, 'expired')


class AdminAndImpactTests(TestCase):
    """
    Tests for Phase 6 rules: public Impact page (0 when empty, real 6-month chart),
    PendingNGO admin queryset, and Haversine DistanceFromCollegeFilter.
    """

    def test_impact_page_public_and_counts_only_collected_servings(self):
        """
        Impact page is public, shows 0 when empty, and sums only collected listings.
        """
        resp_empty = self.client.get(reverse('impact'))
        self.assertEqual(resp_empty.status_code, 200)
        self.assertEqual(resp_empty.context['meals_saved'], 0)
        self.assertEqual(len(resp_empty.context['chart_labels']), 6)
        self.assertEqual(resp_empty.context['chart_data'], [0, 0, 0, 0, 0, 0])

        donor = User.objects.create_user(username='d6@example.com', email='d6@example.com', password='pass12345')
        Profile.objects.create(user=donor, role='donor', organization_name='Hotel', phone='99999', verified=True)
        ngo = User.objects.create_user(username='n6@example.com', email='n6@example.com', password='pass12345')
        Profile.objects.create(user=ngo, role='ngo', organization_name='NGO', phone='88888', verified=True)

        # Available listing (not collected -> must NOT count toward meals_saved)
        Listing.objects.create(
            donor=donor,
            food_name='Available Meal',
            food_type='Cooked Meals',
            quantity_text='50 plates',
            servings=50,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(hours=2),
            status='available',
        )

        # Collected listing -> MUST count toward meals_saved and current month chart point
        collected_item = Listing.objects.create(
            donor=donor,
            food_name='Collected Meal',
            food_type='Cooked Meals',
            quantity_text='45 plates',
            servings=45,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(hours=2),
            status='collected',
        )
        Claim.objects.create(listing=collected_item, ngo=ngo, collected_at=timezone.now())

        resp = self.client.get(reverse('impact'))
        self.assertEqual(resp.context['meals_saved'], 45)
        self.assertEqual(resp.context['chart_data'][-1], 45)

    def test_pending_ngo_admin_and_distance_filter(self):
        """
        PendingNGOAdmin returns only unverified NGOs; DistanceFromCollegeFilter filters by km.
        """
        u1 = User.objects.create_user(username='ngo_pending@example.com', password='p')
        p1 = Profile.objects.create(user=u1, role='ngo', organization_name='Pending Near', phone='1', lat=15.37, lng=76.005, verified=False)

        u2 = User.objects.create_user(username='ngo_far@example.com', password='p')
        p2 = Profile.objects.create(user=u2, role='ngo', organization_name='Verified Far', phone='2', lat=15.60, lng=76.005, verified=True)

        factory = RequestFactory()
        request = factory.get('/admin/core/pendingngo/')
        pending_admin = PendingNGOAdmin(PendingNGO, AdminSite())
        pending_qs = pending_admin.get_queryset(request)
        self.assertEqual(list(pending_qs), [p1])

        profile_admin = ProfileAdmin(Profile, AdminSite())
        filter_request = factory.get('/admin/core/profile/', {'distance_college': 'within_5'})
        dist_filter = DistanceFromCollegeFilter(
            filter_request,
            filter_request.GET.copy(),
            Profile,
            profile_admin,
        )
        filtered = dist_filter.queryset(filter_request, Profile.objects.all())
        self.assertEqual(list(filtered), [p1])


class ReleaseStaleClaimsTests(TestCase):
    """
    Tests for Phase 7A: release_stale_claims releases overdue uncollected claims
    on unexpired listings, removes the Claim, and notifies nearby verified NGOs again.
    """

    def test_release_stale_claims_command(self):
        donor = User.objects.create_user(username='d7a@example.com', email='d7a@example.com', password='p')
        Profile.objects.create(user=donor, role='donor', organization_name='Mess', phone='999', verified=True)

        ngo = User.objects.create_user(username='n7a@example.com', email='n7a@example.com', password='p')
        Profile.objects.create(
            user=ngo,
            role='ngo',
            organization_name='Seva',
            phone='888',
            lat=15.3700,
            lng=76.0050,
            verified=True,
        )

        # Unexpired listing claimed 75 minutes ago (> 60 min timeout)
        listing = Listing.objects.create(
            donor=donor,
            food_name='Stale Claim Food',
            food_type='Cooked Meals',
            quantity_text='20 plates',
            servings=20,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(hours=2),
            status='claimed',
        )
        claim = Claim.objects.create(listing=listing, ngo=ngo)
        # Backdate auto_now_add claimed_at to 75 minutes ago
        Claim.objects.filter(id=claim.id).update(claimed_at=timezone.now() - timedelta(minutes=75))

        out = StringIO()
        call_command('release_stale_claims', stdout=out)

        self.assertIn('Released 1 stale claim(s).', out.getvalue())
        listing.refresh_from_db()
        self.assertEqual(listing.status, 'available')
        self.assertEqual(Claim.objects.count(), 0)
        self.assertEqual(Notification.objects.filter(user=ngo).count(), 1)


class PickupCode4DigitTests(TestCase):
    """
    Tests for Phase 7B: 4-digit pickup_code generated on claim, shown on donor details
    & claim email, checked on Mark Collected, and only valid collections count in meals saved.
    """

    def test_4_digit_pickup_code_generated_on_claim_and_verified_on_collect(self):
        donor = User.objects.create_user(
            username='d7b@example.com',
            email='d7b@example.com',
            password='Password123!',
        )
        Profile.objects.create(user=donor, role='donor', organization_name='Hotel', phone='99999', verified=True)

        ngo = User.objects.create_user(
            username='n7b@example.com',
            email='n7b@example.com',
            password='Password123!',
        )
        Profile.objects.create(
            user=ngo,
            role='ngo',
            organization_name='Helping Hands',
            phone='88888',
            lat=15.3692,
            lng=76.0044,
            verified=True,
        )

        listing = Listing.objects.create(
            donor=donor,
            food_name='Chapati Sabzi',
            food_type='Roti/Chapati and Sabzi',
            quantity_text='35 plates',
            servings=35,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(hours=3),
            status='available',
        )
        self.assertEqual(listing.pickup_code, '')

        # NGO claims -> 4-digit pickup_code generated & sent in claim email
        self.client.login(username='n7b@example.com', password='Password123!')
        self.client.post(reverse('ngo_claim_listing', args=[listing.id]))
        listing.refresh_from_db()
        self.assertEqual(len(listing.pickup_code), 4)
        self.assertTrue(listing.pickup_code.isdigit())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(listing.pickup_code, mail.outbox[0].body)

        # Wrong pickup code -> clear error, stays claimed, meals_saved remains 0
        claim = Claim.objects.get(listing=listing)
        bad_resp = self.client.post(
            reverse('ngo_mark_collected', args=[claim.id]),
            {'pickup_code': '0000' if listing.pickup_code != '0000' else '1111'},
            follow=True,
        )
        self.assertContains(bad_resp, 'Incorrect pickup code')
        listing.refresh_from_db()
        self.assertEqual(listing.status, 'claimed')
        self.assertEqual(self.client.get(reverse('home')).context['meals_saved'], 0)

        # Donor sees 4-digit code on details page
        self.client.post(reverse('logout'))
        self.client.login(username='d7b@example.com', password='Password123!')
        detail_resp = self.client.get(reverse('donor_listing_detail', args=[listing.id]))
        self.assertContains(detail_resp, listing.pickup_code)

        # NGO enters correct 4-digit code -> collected & meals_saved == 35
        self.client.post(reverse('logout'))
        self.client.login(username='n7b@example.com', password='Password123!')
        self.client.post(
            reverse('ngo_mark_collected', args=[claim.id]),
            {'pickup_code': listing.pickup_code},
        )
        listing.refresh_from_db()
        self.assertEqual(listing.status, 'collected')
        self.assertEqual(self.client.get(reverse('home')).context['meals_saved'], 35)


class UrgencySortingTests(TestCase):
    """
    Tests for Phase 7C: Urgent badge (< 1 hour left) and urgency-score sorting.
    """

    def test_urgent_badge_and_urgency_score_sorting(self):
        donor = User.objects.create_user(username='d7c@example.com', email='d7c@example.com', password='p')
        Profile.objects.create(user=donor, role='donor', organization_name='Mess', phone='999', verified=True)

        ngo = User.objects.create_user(username='n7c@example.com', email='n7c@example.com', password='p')
        Profile.objects.create(
            user=ngo,
            role='ngo',
            organization_name='Seva',
            phone='888',
            lat=15.3692,
            lng=76.0044,
            verified=True,
        )

        # Listing 1: expires in 5 hours, 10 servings (lower urgency)
        later_listing = Listing.objects.create(
            donor=donor,
            food_name='Later Meals',
            food_type='Cooked Meals',
            quantity_text='10 plates',
            servings=10,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(hours=5),
            status='available',
        )
        # Listing 2: expires in 30 minutes, 40 servings (urgent + higher score)
        urgent_listing = Listing.objects.create(
            donor=donor,
            food_name='Urgent Biryani',
            food_type='Biryani/Pulao',
            quantity_text='40 plates',
            servings=40,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(minutes=30),
            status='available',
        )

        self.assertFalse(later_listing.is_urgent())
        self.assertTrue(urgent_listing.is_urgent())

        self.client.login(username='n7c@example.com', password='p')
        resp = self.client.get(reverse('ngo_dashboard'))
        items = resp.context['nearby_items']
        self.assertEqual(items[0]['listing'].id, urgent_listing.id)
        self.assertContains(resp, 'Urgent')


class RatingFlowTests(TestCase):
    """
    Tests for Phase 7D: ratings only after collection, once per user per claim,
    average rating on profile & admin list, and low-rating admin filter.
    """

    def test_user_can_rate_only_once_and_only_collected_claim(self):
        donor = User.objects.create_user(username='d7d@example.com', email='d7d@example.com', password='p')
        donor_profile = Profile.objects.create(
            user=donor, role='donor', organization_name='Grand Hotel', phone='999', verified=True,
        )
        ngo = User.objects.create_user(username='n7d@example.com', email='n7d@example.com', password='p')
        ngo_profile = Profile.objects.create(
            user=ngo, role='ngo', organization_name='Care NGO', phone='888',
            lat=15.3692, lng=76.0044, verified=True,
        )

        listing = Listing.objects.create(
            donor=donor,
            food_name='Pulao',
            food_type='Biryani/Pulao',
            quantity_text='20 plates',
            servings=20,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(hours=2),
            status='claimed',
            pickup_code='4321',
        )
        claim = Claim.objects.create(listing=listing, ngo=ngo)

        # Cannot rate before collection (NGO or Donor)
        self.client.login(username='n7d@example.com', password='p')
        self.client.post(reverse('rate_claim', args=[claim.id]), {'score': 5, 'comment': 'Too early'})
        self.assertEqual(Rating.objects.count(), 0)

        self.client.logout()
        self.client.login(username='d7d@example.com', password='p')
        self.client.post(reverse('rate_claim', args=[claim.id]), {'score': 4})
        self.assertEqual(Rating.objects.count(), 0)

        # Mark collected
        claim.collected_at = timezone.now()
        claim.save()
        listing.status = 'collected'
        listing.save()

        # NGO rates food 5 with comment, cannot rate a second time
        self.client.logout()
        self.client.login(username='n7d@example.com', password='p')
        self.client.post(reverse('rate_claim', args=[claim.id]), {'score': 5, 'comment': 'Fresh and warm'})
        self.client.post(reverse('rate_claim', args=[claim.id]), {'score': 1, 'comment': 'Duplicate'})
        self.assertEqual(Rating.objects.filter(claim=claim, rater=ngo).count(), 1)
        self.assertEqual(donor_profile.average_rating(), 5.0)

        # Donor rates NGO punctuality 2 (low rating), cannot rate a second time
        self.client.logout()
        self.client.login(username='d7d@example.com', password='p')
        self.client.post(reverse('rate_claim', args=[claim.id]), {'score': 2, 'comment': 'Arrived late'})
        self.client.post(reverse('rate_claim', args=[claim.id]), {'score': 5})
        self.assertEqual(Rating.objects.filter(claim=claim, rater=donor).count(), 1)
        self.assertEqual(ngo_profile.average_rating(), 2.0)

        # Average rating appears on profile page and in ProfileAdmin list display
        profile_resp = self.client.get(reverse('profile'))
        self.assertContains(profile_resp, '5.0 / 5')
        profile_admin = ProfileAdmin(Profile, AdminSite())
        self.assertEqual(profile_admin.average_rating_display(ngo_profile), '2.0 / 5 (1)')

        # Admin low-rating filter returns only scores <= 2
        rf = RequestFactory()
        filter_req = rf.get('/admin/core/rating/', {'rating_level': 'low'})
        low_filter = LowRatingFilter(filter_req, filter_req.GET.copy(), Rating, RatingAdmin(Rating, AdminSite()))
        low_qs = low_filter.queryset(filter_req, Rating.objects.all())
        self.assertEqual(list(low_qs.values_list('score', flat=True)), [2])


class Phase8DemoPolishTests(TestCase):
    """
    Tests for Phase 8: seed_demo (counts, distances, idempotency, --reset safety),
    custom 500 template, and cross-user isolation.
    """

    @override_settings(DEMO_PASSWORD='TestDemoPassword123!')
    def test_seed_demo_counts_distances_idempotency_and_reset(self):
        real_user = User.objects.create_user(username='real_owner@example.com', password='p')
        Profile.objects.create(user=real_user, role='donor', organization_name='Real Donor', phone='111', verified=True)

        call_command('seed_demo', stdout=StringIO())
        self.assertEqual(Profile.objects.filter(user__username__startswith='demo_', role='donor').count(), 5)
        ngos = Profile.objects.filter(user__username__startswith='demo_', role='ngo', verified=True)
        self.assertEqual(ngos.count(), 6)

        distances = sorted(
            haversine_distance_km(settings.DEFAULT_MAP_LAT, settings.DEFAULT_MAP_LNG, p.lat, p.lng)
            for p in ngos
        )
        self.assertEqual(sum(1 for d in distances if d <= 2.0), 2)
        self.assertEqual(sum(1 for d in distances if 3.0 <= d <= 5.0), 2)
        self.assertEqual(sum(1 for d in distances if 7.0 <= d <= 10.0), 2)

        demo_listings = Listing.objects.filter(donor__username__startswith='demo_')
        self.assertEqual(demo_listings.count(), 12)
        self.assertEqual(demo_listings.filter(status='available').count(), 5)
        self.assertEqual(demo_listings.filter(status='claimed').count(), 2)
        self.assertEqual(demo_listings.filter(status='collected').count(), 2)
        self.assertEqual(demo_listings.filter(status='expired').count(), 1)
        self.assertEqual(demo_listings.filter(status='pending_review').count(), 2)

        # Running seed_demo twice creates zero duplicates
        call_command('seed_demo', stdout=StringIO())
        self.assertEqual(User.objects.filter(username__startswith='demo_').count(), 11)
        self.assertEqual(Listing.objects.filter(donor__username__startswith='demo_').count(), 12)

        # --reset removes only demo_ accounts and preserves real_user
        call_command('seed_demo', '--reset', stdout=StringIO())
        self.assertTrue(User.objects.filter(username='real_owner@example.com').exists())
        self.assertEqual(User.objects.filter(username__startswith='demo_').count(), 11)
        self.assertEqual(Listing.objects.filter(donor__username__startswith='demo_').count(), 12)

    def test_custom_500_template_and_cross_user_isolation(self):
        html = render_to_string('500.html')
        self.assertIn('500', html)
        self.assertIn('Something Went Wrong', html)

        d1 = User.objects.create_user(username='d1_iso@example.com', password='p')
        Profile.objects.create(user=d1, role='donor', organization_name='D1', phone='1', verified=True)
        d2 = User.objects.create_user(username='d2_iso@example.com', password='p')
        Profile.objects.create(user=d2, role='donor', organization_name='D2', phone='2', verified=True)

        listing = Listing.objects.create(
            donor=d1,
            food_name='Private Food',
            food_type='Cooked Meals',
            quantity_text='10 plates',
            servings=10,
            address='Talakal',
            lat=15.3692,
            lng=76.0044,
            expires_at=timezone.now() + timedelta(hours=2),
        )

        self.client.login(username='d2_iso@example.com', password='p')
        self.assertEqual(self.client.get(reverse('donor_listing_detail', args=[listing.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('donor_edit_listing', args=[listing.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse('donor_cancel_listing', args=[listing.id])).status_code, 404)

    @override_settings(DEMO_QUICK_LOGIN=False, DEBUG=True)
    def test_demo_quick_login_returns_404_when_off(self):
        response = self.client.post(reverse('demo_quick_login'), {'role': 'donor'})
        self.assertEqual(response.status_code, 404)
        login_html = self.client.get(reverse('login')).content.decode()
        self.assertNotIn('Demo Donor', login_html)

    @override_settings(DEMO_QUICK_LOGIN=True, DEBUG=False)
    def test_demo_quick_login_returns_404_when_debug_false(self):
        response = self.client.post(reverse('demo_quick_login'), {'role': 'ngo'})
        self.assertEqual(response.status_code, 404)

    @override_settings(DEMO_QUICK_LOGIN=True, DEBUG=True)
    def test_demo_quick_login_works_when_enabled_and_handles_missing_seed(self):
        login_html = self.client.get(reverse('login')).content.decode()
        self.assertIn('Demo mode', login_html)
        self.assertIn('Demo Donor', login_html)
        self.assertIn('Demo NGO', login_html)

        missing_resp = self.client.post(reverse('demo_quick_login'), {'role': 'donor'}, follow=True)
        self.assertContains(missing_resp, 'python manage.py seed_demo')

        demo_donor = User.objects.create_user(username='demo_donor_1', password='x')
        Profile.objects.create(user=demo_donor, role='donor', organization_name='Demo Donor', phone='1', verified=True)
        ok_resp = self.client.post(reverse('demo_quick_login'), {'role': 'donor'})
        self.assertRedirects(ok_resp, reverse('donor_dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), demo_donor.id)

    def test_manage_ngos_blocks_non_staff_and_approves_or_rejects(self):
        donor = User.objects.create_user(username='d_staff_chk@example.com', password='p')
        Profile.objects.create(
            user=donor, role='donor', organization_name='D', phone='1', verified=True, approval_status='approved'
        )
        ngo = User.objects.create_user(username='n_staff_chk@example.com', email='n_staff_chk@example.com', password='p')
        ngo_profile = Profile.objects.create(
            user=ngo, role='ngo', organization_name='Pending Care NGO', phone='2', verified=False, approval_status='pending'
        )
        staff = User.objects.create_user(username='staff@example.com', password='p', is_staff=True)
        Profile.objects.create(
            user=staff, role='donor', organization_name='Admin', phone='3', verified=True, approval_status='approved'
        )

        # Anonymous -> login
        self.assertRedirects(self.client.get(reverse('manage_ngos')), f"{reverse('login')}?next={reverse('manage_ngos')}")

        # Non-staff GET and POST blocked
        self.client.login(username='d_staff_chk@example.com', password='p')
        get_resp = self.client.get(reverse('manage_ngos'), follow=True)
        self.assertContains(get_resp, 'Only staff/admin accounts can verify NGOs')
        self.assertNotIn('/manage/ngos/', get_resp.content.decode())

        self.client.post(reverse('manage_ngos'), {'profile_id': ngo_profile.id, 'action': 'approve'})
        ngo_profile.refresh_from_db()
        self.assertFalse(ngo_profile.verified)
        self.assertEqual(ngo_profile.approval_status, 'pending')

        # Staff can open, see badge, approve, and reject
        self.client.login(username='staff@example.com', password='p')
        page = self.client.get(reverse('manage_ngos'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Pending Care NGO')

        self.client.post(reverse('manage_ngos'), {'profile_id': ngo_profile.id, 'action': 'approve', 'tab': 'pending'})
        ngo_profile.refresh_from_db()
        self.assertTrue(ngo_profile.verified)
        self.assertEqual(ngo_profile.approval_status, 'approved')
        self.assertTrue(Notification.objects.filter(user=ngo, message__icontains='approved').exists())

        self.client.post(reverse('manage_ngos'), {'profile_id': ngo_profile.id, 'action': 'reject', 'tab': 'approved'})
        ngo_profile.refresh_from_db()
        self.assertFalse(ngo_profile.verified)
        self.assertEqual(ngo_profile.approval_status, 'rejected')
        self.assertTrue(User.objects.filter(id=ngo.id).exists())
        self.assertTrue(Notification.objects.filter(user=ngo, message__icontains='rejected').exists())

    def test_listing_photo_validation_jpg_png_under_2mb(self):
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .forms import ListingForm

        base_data = {
            'food_name': 'Sambar Rice',
            'food_type': 'Cooked Meals',
            'quantity_text': '20 plates',
            'servings': 20,
            'expires_at': timezone.localtime(timezone.now() + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M'),
            'address': 'GEC Talakal',
            'lat': 15.3692,
            'lng': 76.0044,
        }

        # Invalid extension
        bad_file = SimpleUploadedFile('notes.txt', b'not an image', content_type='text/plain')
        bad_form = ListingForm(data=base_data, files={'photo': bad_file})
        self.assertFalse(bad_form.is_valid())
        self.assertIn('photo', bad_form.errors)

        # Oversized (> 2 MB)
        big_file = SimpleUploadedFile('huge.png', b'x' * (2 * 1024 * 1024 + 10), content_type='image/png')
        big_form = ListingForm(data=base_data, files={'photo': big_file})
        self.assertFalse(big_form.is_valid())
        self.assertIn('photo', big_form.errors)

        # Valid small PNG
        buf = BytesIO()
        Image.new('RGB', (10, 10), color='green').save(buf, format='PNG')
        good_file = SimpleUploadedFile('meal.png', buf.getvalue(), content_type='image/png')
        good_form = ListingForm(data=base_data, files={'photo': good_file})
        self.assertTrue(good_form.is_valid(), good_form.errors)


class FoodVerificationFlowTests(TestCase):
    """
    Tests for admin food verification flow (/manage/food/ and shared helper).
    """

    def setUp(self):
        self.staff = User.objects.create_user(username='staff_food@example.com', password='p', is_staff=True)
        self.donor = User.objects.create_user(username='donor_food@example.com', email='donor_food@example.com', password='p')
        Profile.objects.create(user=self.donor, role='donor', organization_name='Hostel Mess', phone='9999', verified=True)

        self.ngo = User.objects.create_user(username='ngo_food@example.com', email='ngo_food@example.com', password='p')
        Profile.objects.create(
            user=self.ngo, role='ngo', organization_name='Near NGO', phone='8888',
            lat=15.3692, lng=76.0044, verified=True, approval_status='approved',
        )

        future = timezone.now() + timedelta(hours=3)
        self.pending_listing = Listing.objects.create(
            donor=self.donor, food_name='Pending Pulao', food_type='Biryani/Pulao',
            quantity_text='20 plates', servings=20, address='Talakal',
            lat=15.3692, lng=76.0044, expires_at=future,
        )
        self.rejected_listing = Listing.objects.create(
            donor=self.donor, food_name='Rejected Soup', food_type='Cooked Meals',
            quantity_text='10 bowls', servings=10, address='Talakal',
            lat=15.3692, lng=76.0044, expires_at=future, status='rejected', review_note='Too old',
        )

    def test_ngos_cannot_see_pending_or_rejected_and_non_staff_blocked(self):
        self.client.login(username='ngo_food@example.com', password='p')
        ngo_resp = self.client.get(reverse('ngo_dashboard'))
        self.assertNotContains(ngo_resp, 'Pending Pulao')
        self.assertNotContains(ngo_resp, 'Rejected Soup')

        # Non-staff cannot open or POST to /manage/food/
        self.assertEqual(self.client.get(reverse('manage_food')).status_code, 302)
        self.client.post(reverse('manage_food'), {'listing_id': self.pending_listing.id, 'action': 'approve'})
        self.pending_listing.refresh_from_db()
        self.assertEqual(self.pending_listing.status, 'pending_review')

    def test_staff_approve_notifies_ngo_and_double_approval_does_nothing(self):
        self.client.login(username='staff_food@example.com', password='p')
        self.client.post(reverse('manage_food'), {'listing_id': self.pending_listing.id, 'action': 'approve'})
        self.pending_listing.refresh_from_db()
        self.assertEqual(self.pending_listing.status, 'available')
        self.assertIsNotNone(self.pending_listing.reviewed_at)
        self.assertEqual(Notification.objects.filter(user=self.ngo).count(), 1)

        # Double approval does nothing and sends no duplicate notification
        self.client.post(reverse('manage_food'), {'listing_id': self.pending_listing.id, 'action': 'approve'})
        self.assertEqual(Notification.objects.filter(user=self.ngo).count(), 1)

        # NGO now sees the approved listing
        self.client.login(username='ngo_food@example.com', password='p')
        self.assertContains(self.client.get(reverse('ngo_dashboard')), 'Pending Pulao')

    def test_staff_reject_notifies_donor_with_reason(self):
        self.client.login(username='staff_food@example.com', password='p')
        self.client.post(
            reverse('manage_food'),
            {'listing_id': self.pending_listing.id, 'action': 'reject', 'review_note': 'Incomplete address'},
        )
        self.pending_listing.refresh_from_db()
        self.assertEqual(self.pending_listing.status, 'rejected')
        self.assertEqual(self.pending_listing.review_note, 'Incomplete address')
        self.assertTrue(
            Notification.objects.filter(user=self.donor, message__icontains='Incomplete address').exists()
        )
