"""
core/management/commands/release_stale_claims.py
Custom Django management command to release stale claims that were not collected
within CLAIM_TIMEOUT_MINUTES, as long as the listing has not expired yet.
Run with: python manage.py release_stale_claims
"""

from datetime import timedelta
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from core.models import Claim
from core.utils import notify_nearby_ngos_for_listing


class Command(BaseCommand):
    help = 'Releases claimed listings not collected within CLAIM_TIMEOUT_MINUTES if still unexpired.'

    def handle(self, *args, **options):
        """
        Finds stale uncollected claims on unexpired listings, sets the listing back
        to 'available', deletes the Claim, and notifies nearby verified NGOs again.

        Example:
            $ python manage.py release_stale_claims
            Released 1 stale claim(s).
        """
        now = timezone.now()
        cutoff_time = now - timedelta(minutes=settings.CLAIM_TIMEOUT_MINUTES)

        stale_claims = Claim.objects.filter(
            collected_at__isnull=True,
            claimed_at__lte=cutoff_time,
            listing__status='claimed',
            listing__expires_at__gt=now,
        ).select_related('listing', 'listing__donor', 'listing__donor__profile')

        released_listings = []
        for claim in stale_claims:
            with transaction.atomic():
                listing = claim.listing
                listing.status = 'available'
                listing.pickup_code = ''
                listing.save()
                claim.delete()
                released_listings.append(listing)

        # Notify nearby verified NGOs again after the database update succeeds.
        for listing in released_listings:
            notify_nearby_ngos_for_listing(listing, send_email=False)

        self.stdout.write(f"Released {len(released_listings)} stale claim(s).")
