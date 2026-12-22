"""
core/management/commands/seed_demo.py
Creates demo donors, verified NGOs at varied distances, and mixed-status listings
around the configured college coordinates using DEMO_PASSWORD from .env.
Run with:
    python manage.py seed_demo
    python manage.py seed_demo --reset
"""

from datetime import timedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from core.models import Claim, Listing, Profile


class Command(BaseCommand):
    help = 'Seeds 5 demo donors, 6 verified NGOs, and 10 mixed-status listings around the college.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Delete only demo_ accounts and their data before seeding.',
        )

    def handle(self, *args, **options):
        demo_password = settings.DEMO_PASSWORD
        if not demo_password:
            raise CommandError('DEMO_PASSWORD is not set in .env.')

        base_lat = settings.DEFAULT_MAP_LAT
        base_lng = settings.DEFAULT_MAP_LNG

        with transaction.atomic():
            if options['reset']:
                deleted_count, _ = User.objects.filter(username__startswith='demo_').delete()
                self.stdout.write(f"Reset: removed {deleted_count} demo record(s).")

            donors_spec = [
                ('demo_donor_1', 'GEC Talakal Hostel Mess', '9000000001', 'Talakal Campus Rd', 0.002, 0.001),
                ('demo_donor_2', 'Koppal Annapurna Bhavan', '9000000002', 'Station Rd, Talakal', -0.003, 0.002),
                ('demo_donor_3', 'Tungabhadra Convention Hall', '9000000003', 'NH-67 Bypass, Talakal', 0.005, -0.003),
                ('demo_donor_4', 'Sri Krishna Udupi Hotel', '9000000004', 'Bus Stand Circle', -0.004, -0.002),
                ('demo_donor_5', 'Campus Bakery & Cafe', '9000000005', 'College Gate, Talakal', 0.001, 0.004),
            ]

            donors = []
            created_users = 0
            for username, org, phone, addr, d_lat, d_lng in donors_spec:
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={
                        'email': f"{username}@example.com",
                        'first_name': org,
                    },
                )
                if created:
                    user.set_password(demo_password)
                    user.save()
                    created_users += 1

                Profile.objects.get_or_create(
                    user=user,
                    defaults={
                        'role': 'donor',
                        'organization_name': org,
                        'phone': phone,
                        'address': addr,
                        'lat': round(base_lat + d_lat, 6),
                        'lng': round(base_lng + d_lng, 6),
                        'verified': True,
                        'approval_status': 'approved',
                    },
                )
                donors.append(user)

            # 6 verified NGOs: 2 within 2 km, 2 at 3-5 km, 2 at 7-10 km (~111.19 km per deg lat)
            ngos_spec = [
                ('demo_ngo_1', 'Talakal Seva Trust', '9100000001', 'Near GEC Talakal', 0.0072, 0.0),       # ~0.8 km
                ('demo_ngo_2', 'Gramin Arogya NGO', '9100000002', 'Talakal East', -0.0135, 0.0),          # ~1.5 km
                ('demo_ngo_3', 'Koppal Hope Foundation', '9100000003', 'Bhanapur Cross', 0.0315, 0.0),    # ~3.5 km
                ('demo_ngo_4', 'Nava Jeevana Sangha', '9100000004', 'Kuknoor Road', -0.0405, 0.0),        # ~4.5 km
                ('demo_ngo_5', 'Karuna Food Rescue', '9100000005', 'Koppal Town North', 0.0675, 0.0),     # ~7.5 km
                ('demo_ngo_6', 'Bhoomi Care Collective', '9100000006', 'Yelburga Road', -0.0810, 0.0),   # ~9.0 km
            ]

            ngos = []
            for username, org, phone, addr, d_lat, d_lng in ngos_spec:
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={
                        'email': f"{username}@example.com",
                        'first_name': org,
                    },
                )
                if created:
                    user.set_password(demo_password)
                    user.save()
                    created_users += 1

                Profile.objects.get_or_create(
                    user=user,
                    defaults={
                        'role': 'ngo',
                        'organization_name': org,
                        'phone': phone,
                        'address': addr,
                        'lat': round(base_lat + d_lat, 6),
                        'lng': round(base_lng + d_lng, 6),
                        'verified': True,
                        'approval_status': 'approved',
                    },
                )
                ngos.append(user)

            now = timezone.now()
            # 12 listings: 5 available, 2 claimed, 2 collected, 1 expired, 2 pending_review
            listings_spec = [
                # 5 available
                (donors[0], 'Urgent Veg Biryani', 'Biryani/Pulao', '40 plates', 40, 'available', timedelta(minutes=45), 0.002, 0.001, ''),
                (donors[1], 'Chapati & Dal Fry', 'Roti/Chapati and Sabzi', '30 plates', 30, 'available', timedelta(hours=2), -0.003, 0.002, ''),
                (donors[2], 'Wedding Pulao Trays', 'Biryani/Pulao', '60 plates', 60, 'available', timedelta(hours=3), 0.005, -0.003, ''),
                (donors[3], 'Idli Vada Breakfast', 'Breakfast Items', '25 plates', 25, 'available', timedelta(hours=4), -0.004, -0.002, ''),
                (donors[4], 'Bakery Bread & Buns', 'Snacks and Bakery', '35 packs', 35, 'available', timedelta(hours=5), 0.001, 0.004, ''),
                # 2 claimed
                (donors[0], 'Sambar Rice Dinner', 'Cooked Meals', '45 plates', 45, 'claimed', timedelta(hours=2), 0.002, 0.001, '2468'),
                (donors[1], 'Paneer Curry & Roti', 'Roti/Chapati and Sabzi', '20 plates', 20, 'claimed', timedelta(hours=3), -0.003, 0.002, '1357'),
                # 2 collected
                (donors[2], 'Festive Sweet Boxes', 'Sweets and Desserts', '50 boxes', 50, 'collected', timedelta(hours=4), 0.005, -0.003, '8642'),
                (donors[3], 'Curd Rice & Pickle', 'Cooked Meals', '30 bowls', 30, 'collected', timedelta(hours=4), -0.004, -0.002, '9753'),
                # 1 expired
                (donors[4], 'Evening Samosa Batch', 'Snacks and Bakery', '25 pieces', 25, 'expired', timedelta(hours=-2), 0.001, 0.004, ''),
                # 2 pending_review (waiting for admin approval in /manage/food/)
                (donors[0], 'Fresh Masala Dosa', 'Breakfast Items', '20 plates', 20, 'pending_review', timedelta(hours=3), 0.002, 0.001, ''),
                (donors[2], 'Mixed Fruit Platter', 'Fruits and Vegetables', '15 boxes', 15, 'pending_review', timedelta(hours=4), 0.005, -0.003, ''),
            ]

            created_listings = 0
            for idx, (donor, food_name, food_type, qty, servings, status, delta, d_lat, d_lng, code) in enumerate(listings_spec):
                listing, created = Listing.objects.get_or_create(
                    donor=donor,
                    food_name=food_name,
                    defaults={
                        'food_type': food_type,
                        'description': f"Demo surplus food from {donor.first_name}.",
                        'quantity_text': qty,
                        'servings': servings,
                        'address': donor.profile.address,
                        'lat': round(base_lat + d_lat, 6),
                        'lng': round(base_lng + d_lng, 6),
                        'expires_at': now + delta,
                        'status': status,
                        'pickup_code': code,
                    },
                )
                if created:
                    created_listings += 1

                if status in ('claimed', 'collected'):
                    ngo_user = ngos[idx % 2]
                    Claim.objects.get_or_create(
                        listing=listing,
                        defaults={
                            'ngo': ngo_user,
                            'collected_at': now - timedelta(minutes=15) if status == 'collected' else None,
                        },
                    )

        self.stdout.write(
            f"Demo seed complete: {created_users} new demo user(s), {created_listings} new listing(s)."
        )
