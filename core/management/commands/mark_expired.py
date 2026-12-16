"""
core/management/commands/mark_expired.py
Custom Django management command to mark overdue available listings as expired.
Run with: python manage.py mark_expired
"""

from django.core.management.base import BaseCommand
from django.utils import timezone
from core.models import Listing


class Command(BaseCommand):
    help = 'Marks available food listings whose expires_at time has passed as expired.'

    def handle(self, *args, **options):
        """
        Finds overdue available listings, updates their status to 'expired',
        and prints how many rows were updated.

        Example:
            $ python manage.py mark_expired
            Marked 2 listing(s) as expired.
        """
        now = timezone.now()
        updated_count = Listing.objects.filter(
            status='available',
            expires_at__lte=now,
        ).update(status='expired')

        self.stdout.write(f"Marked {updated_count} listing(s) as expired.")
