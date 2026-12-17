"""
core/views.py
Function-based views for Surplus Food Connect.
Handles public landing page, role selection, signup, login, role redirects,
and placeholder Donor/NGO dashboards.
"""

from datetime import timedelta
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from .decorators import role_required
from .forms import ListingForm, LoginForm, ProfileForm, RatingForm, SignupForm
from .models import Claim, FOOD_TYPE_CHOICES, Listing, Notification, Profile, Rating, generate_pickup_code
from .utils import (
    calculate_urgency_score,
    haversine_distance_km,
    notify_nearby_ngos_for_listing,
    notify_user,
    send_safe_email,
    set_profile_approval_status,
)


# ==============================================================================
# 1. PUBLIC LANDING PAGE
# ==============================================================================

def home(request):
    """
    Renders the public landing page with real database counters (0 when empty)
    and contact details read from settings/.env.

    Example:
        GET / -> renders templates/core/home.html
    """
    # Real meals saved = sum of servings on COLLECTED listings (0 if none).
    meals_result = Listing.objects.filter(status='collected').aggregate(total=Sum('servings'))
    meals_saved = meals_result['total'] or 0

    # Real counts of verified donors and verified NGOs.
    donor_count = Profile.objects.filter(role='donor', verified=True).count()
    ngo_count = Profile.objects.filter(role='ngo', verified=True).count()

    context = {
        'meals_saved': meals_saved,
        'donor_count': donor_count,
        'ngo_count': ngo_count,
        'contact_email': settings.CONTACT_EMAIL,
        'contact_phone': settings.CONTACT_PHONE,
    }
    return render(request, 'core/home.html', context)


# ==============================================================================
# 2. ROLE SELECTION, SIGNUP & LOGIN
# ==============================================================================

def choose_role(request):
    """
    Shows the Role Selection page (Food Donor or NGO / Receiver).

    Example:
        GET /choose-role/ -> renders templates/core/choose_role.html
    """
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')

    return render(request, 'core/choose_role.html', {
        'contact_email': settings.CONTACT_EMAIL,
        'contact_phone': settings.CONTACT_PHONE,
    })


@login_required
def manage_ngos(request):
    """
    In-site Admin NGO verification page (/manage/ngos/).
    Only staff or superuser accounts can view or POST approve/reject actions.
    """
    if not (request.user.is_staff or request.user.is_superuser):
        messages.error(request, 'Access denied. Only staff/admin accounts can verify NGOs.')
        return redirect('dashboard_redirect')

    tab = request.GET.get('tab', 'pending').strip().lower()
    if tab not in ('pending', 'approved', 'rejected'):
        tab = 'pending'

    if request.method == 'POST':
        profile_id = request.POST.get('profile_id')
        action = request.POST.get('action', '').strip().lower()
        next_tab = request.POST.get('tab', tab).strip().lower()
        if next_tab not in ('pending', 'approved', 'rejected'):
            next_tab = 'pending'

        ngo_profile = get_object_or_404(Profile, id=profile_id, role='ngo')

        if action == 'approve':
            set_profile_approval_status(ngo_profile, 'approved')
            notify_user(
                ngo_profile.user,
                'Your NGO account has been approved! You can now browse and claim nearby food.',
                link=reverse('ngo_dashboard'),
            )
            send_safe_email(
                subject='NGO Account Approved — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Good news! Your NGO account has been approved by our admin team.\n"
                    f"You can now log in, pin your location, and claim nearby surplus food donations.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.success(request, f"{ngo_profile.organization_name} has been approved.")
        elif action == 'reject':
            set_profile_approval_status(ngo_profile, 'rejected')
            notify_user(
                ngo_profile.user,
                'Your NGO verification request was rejected. Your account remains active; please contact admin for details.',
                link=reverse('profile'),
            )
            send_safe_email(
                subject='NGO Verification Update — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Your NGO verification request was not approved at this time.\n"
                    f"Your account has been kept active; please update your profile details or contact support.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.info(request, f"{ngo_profile.organization_name} has been marked as rejected.")

        return redirect(f"{reverse('manage_ngos')}?tab={next_tab}")

    ngo_qs = Profile.objects.filter(role='ngo').select_related('user').order_by('-user__date_joined')
    pending_count = ngo_qs.filter(approval_status='pending').count()
    approved_count = ngo_qs.filter(approval_status='approved').count()
    rejected_count = ngo_qs.filter(approval_status='rejected').count()
    ngos = ngo_qs.filter(approval_status=tab)
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    return render(request, 'core/manage_ngos.html', {
        'tab': tab,
        'ngos': ngos,
        'pending_count': pending_count,
        'approved_count': approved_count,
        'rejected_count': rejected_count,
        'default_lat': settings.DEFAULT_MAP_LAT,
        'default_lng': settings.DEFAULT_MAP_LNG,
        'unread_notifications_count': unread_count,
    })


def signup_view(request):
    """
    Registers a new Donor (verified immediately) or NGO (unverified until admin approves).

    Example:
        GET /signup/?role=donor -> shows Donor signup form
        POST /signup/?role=ngo -> creates User + unverified NGO Profile
    """
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')

    role = request.GET.get('role', 'donor').strip().lower()
    if role not in ('donor', 'ngo'):
        return redirect('choose_role')

    if request.method == 'POST':
        form = SignupForm(request.POST, role=role)
        if form.is_valid():
            email = form.cleaned_data['email']
            full_name = form.cleaned_data['full_name'].strip()
            org_name = form.cleaned_data['organization_name'].strip() or full_name

            # Create Django User using email as username so login by email is seamless.
            user = User.objects.create_user(
                username=email,
                email=email,
                password=form.cleaned_data['password'],
                first_name=full_name,
            )

            # Business rule: donors are verified on signup; NGOs start unverified.
            is_verified = True if role == 'donor' else False
            initial_status = 'approved' if role == 'donor' else 'pending'

            Profile.objects.create(
                user=user,
                role=role,
                organization_name=org_name,
                phone=form.cleaned_data['phone'].strip(),
                address=form.cleaned_data.get('address', '').strip(),
                verified=is_verified,
                approval_status=initial_status,
            )

            # Log the new user in right away and redirect to their dashboard.
            login(request, user)
            if role == 'ngo':
                messages.info(
                    request,
                    'Account created! Your NGO profile is pending admin verification.',
                )
            else:
                messages.success(request, 'Welcome! Your Donor account is ready.')
            return redirect('dashboard_redirect')
    else:
        form = SignupForm(role=role)

    return render(request, 'core/signup.html', {
        'form': form,
        'role': role,
        'contact_email': settings.CONTACT_EMAIL,
        'contact_phone': settings.CONTACT_PHONE,
    })


@login_required
def manage_ngos(request):
    """
    In-site Admin NGO verification page (/manage/ngos/).
    Only staff or superuser accounts can view or POST approve/reject actions.
    """
    if not (request.user.is_staff or request.user.is_superuser):
        messages.error(request, 'Access denied. Only staff/admin accounts can verify NGOs.')
        return redirect('dashboard_redirect')

    tab = request.GET.get('tab', 'pending').strip().lower()
    if tab not in ('pending', 'approved', 'rejected'):
        tab = 'pending'

    if request.method == 'POST':
        profile_id = request.POST.get('profile_id')
        action = request.POST.get('action', '').strip().lower()
        next_tab = request.POST.get('tab', tab).strip().lower()
        if next_tab not in ('pending', 'approved', 'rejected'):
            next_tab = 'pending'

        ngo_profile = get_object_or_404(Profile, id=profile_id, role='ngo')

        if action == 'approve':
            set_profile_approval_status(ngo_profile, 'approved')
            notify_user(
                ngo_profile.user,
                'Your NGO account has been approved! You can now browse and claim nearby food.',
                link=reverse('ngo_dashboard'),
            )
            send_safe_email(
                subject='NGO Account Approved — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Good news! Your NGO account has been approved by our admin team.\n"
                    f"You can now log in, pin your location, and claim nearby surplus food donations.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.success(request, f"{ngo_profile.organization_name} has been approved.")
        elif action == 'reject':
            set_profile_approval_status(ngo_profile, 'rejected')
            notify_user(
                ngo_profile.user,
                'Your NGO verification request was rejected. Your account remains active; please contact admin for details.',
                link=reverse('profile'),
            )
            send_safe_email(
                subject='NGO Verification Update — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Your NGO verification request was not approved at this time.\n"
                    f"Your account has been kept active; please update your profile details or contact support.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.info(request, f"{ngo_profile.organization_name} has been marked as rejected.")

        return redirect(f"{reverse('manage_ngos')}?tab={next_tab}")

    ngo_qs = Profile.objects.filter(role='ngo').select_related('user').order_by('-user__date_joined')
    pending_count = ngo_qs.filter(approval_status='pending').count()
    approved_count = ngo_qs.filter(approval_status='approved').count()
    rejected_count = ngo_qs.filter(approval_status='rejected').count()
    ngos = ngo_qs.filter(approval_status=tab)
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    return render(request, 'core/manage_ngos.html', {
        'tab': tab,
        'ngos': ngos,
        'pending_count': pending_count,
        'approved_count': approved_count,
        'rejected_count': rejected_count,
        'default_lat': settings.DEFAULT_MAP_LAT,
        'default_lng': settings.DEFAULT_MAP_LNG,
        'unread_notifications_count': unread_count,
    })


def login_view(request):
    """
    Authenticates a user by email and password, then redirects based on their role.

    Example:
        POST /login/ -> authenticates and redirects to dashboard_redirect
    """
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')

    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email'].strip().lower()
            password = form.cleaned_data['password']

            # Look up by email so users who also log in with username still work.
            user = authenticate(request, username=email, password=password)
            if user is None:
                matched_user = User.objects.filter(email=email).first()
                if matched_user:
                    user = authenticate(
                        request,
                        username=matched_user.username,
                        password=password,
                    )

            if user is not None:
                login(request, user)
                return redirect('dashboard_redirect')

            messages.error(request, 'Invalid email or password. Please try again.')
    else:
        form = LoginForm()

    return render(request, 'core/login.html', {
        'form': form,
        'demo_quick_login_enabled': settings.DEMO_QUICK_LOGIN and settings.DEBUG,
        'contact_email': settings.CONTACT_EMAIL,
        'contact_phone': settings.CONTACT_PHONE,
    })


@login_required
def manage_ngos(request):
    """
    In-site Admin NGO verification page (/manage/ngos/).
    Only staff or superuser accounts can view or POST approve/reject actions.
    """
    if not (request.user.is_staff or request.user.is_superuser):
        messages.error(request, 'Access denied. Only staff/admin accounts can verify NGOs.')
        return redirect('dashboard_redirect')

    tab = request.GET.get('tab', 'pending').strip().lower()
    if tab not in ('pending', 'approved', 'rejected'):
        tab = 'pending'

    if request.method == 'POST':
        profile_id = request.POST.get('profile_id')
        action = request.POST.get('action', '').strip().lower()
        next_tab = request.POST.get('tab', tab).strip().lower()
        if next_tab not in ('pending', 'approved', 'rejected'):
            next_tab = 'pending'

        ngo_profile = get_object_or_404(Profile, id=profile_id, role='ngo')

        if action == 'approve':
            set_profile_approval_status(ngo_profile, 'approved')
            notify_user(
                ngo_profile.user,
                'Your NGO account has been approved! You can now browse and claim nearby food.',
                link=reverse('ngo_dashboard'),
            )
            send_safe_email(
                subject='NGO Account Approved — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Good news! Your NGO account has been approved by our admin team.\n"
                    f"You can now log in, pin your location, and claim nearby surplus food donations.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.success(request, f"{ngo_profile.organization_name} has been approved.")
        elif action == 'reject':
            set_profile_approval_status(ngo_profile, 'rejected')
            notify_user(
                ngo_profile.user,
                'Your NGO verification request was rejected. Your account remains active; please contact admin for details.',
                link=reverse('profile'),
            )
            send_safe_email(
                subject='NGO Verification Update — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Your NGO verification request was not approved at this time.\n"
                    f"Your account has been kept active; please update your profile details or contact support.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.info(request, f"{ngo_profile.organization_name} has been marked as rejected.")

        return redirect(f"{reverse('manage_ngos')}?tab={next_tab}")

    ngo_qs = Profile.objects.filter(role='ngo').select_related('user').order_by('-user__date_joined')
    pending_count = ngo_qs.filter(approval_status='pending').count()
    approved_count = ngo_qs.filter(approval_status='approved').count()
    rejected_count = ngo_qs.filter(approval_status='rejected').count()
    ngos = ngo_qs.filter(approval_status=tab)
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    return render(request, 'core/manage_ngos.html', {
        'tab': tab,
        'ngos': ngos,
        'pending_count': pending_count,
        'approved_count': approved_count,
        'rejected_count': rejected_count,
        'default_lat': settings.DEFAULT_MAP_LAT,
        'default_lng': settings.DEFAULT_MAP_LNG,
        'unread_notifications_count': unread_count,
    })


def demo_quick_login(request):
    """
    Logs in demo_donor_1 or demo_ngo_1 without a typed password for local demos.
    Returns 404 unless BOTH DEMO_QUICK_LOGIN and DEBUG are True.

    Example:
        POST /demo-login/ with role=donor -> logs in demo_donor_1 and redirects
    """
    if not (settings.DEMO_QUICK_LOGIN and settings.DEBUG):
        raise Http404()

    if request.method != 'POST':
        return redirect('login')

    role = request.POST.get('role', '').strip().lower()
    demo_usernames = {
        'donor': 'demo_donor_1',
        'ngo': 'demo_ngo_1',
    }
    username = demo_usernames.get(role)

    # Extra safety guard: never allow quick-login for any non-demo account.
    if not username or not username.startswith('demo_'):
        raise Http404()

    user = User.objects.filter(username=username).first()
    if user is None:
        messages.warning(
            request,
            "Demo accounts do not exist yet. Run 'python manage.py seed_demo' first.",
        )
        return redirect('login')

    login(request, user)
    return redirect('donor_dashboard' if role == 'donor' else 'ngo_dashboard')


# ==============================================================================
# 3. POST-LOGIN REDIRECT & PLACEHOLDER DASHBOARDS
# ==============================================================================

@login_required
def dashboard_redirect(request):
    """
    Sends logged-in users to the right place:
    - Staff/admin -> /admin/
    - Donor -> donor_dashboard
    - NGO -> ngo_dashboard

    Example:
        GET /dashboard/ -> redirects based on user role
    """
    if request.user.is_staff or request.user.is_superuser:
        return redirect('/admin/')

    if hasattr(request.user, 'profile'):
        if request.user.profile.role == 'donor':
            return redirect('donor_dashboard')
        if request.user.profile.role == 'ngo':
            return redirect('ngo_dashboard')

    return redirect('home')


@role_required('donor')
def donor_dashboard(request):
    """
    Donor Dashboard with greeting, real stat cards, and recent donations.
    Unverified donors see a warning and cannot post.

    Example:
        GET /donor/dashboard/ -> renders templates/core/donor_dashboard.html
    """
    now = timezone.now()
    my_listings = Listing.objects.filter(donor=request.user)

    total_donations = my_listings.count()
    meals_result = my_listings.filter(status='collected').aggregate(total=Sum('servings'))
    meals_shared = meals_result['total'] or 0
    active_listings = my_listings.filter(status='available', expires_at__gt=now).count()
    recent_listings = my_listings.order_by('-created_at')[:5]

    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return render(request, 'core/donor_dashboard.html', {
        'total_donations': total_donations,
        'meals_shared': meals_shared,
        'active_listings': active_listings,
        'recent_listings': recent_listings,
        'unread_notifications_count': unread_count,
    })


@role_required('donor')
def donor_add_listing(request):
    """
    Allows a verified Donor to post a new surplus food listing with a Leaflet map pin.

    Example:
        GET /donor/donate/ -> shows Add Food Donation form
        POST /donor/donate/ -> validates and saves new Listing
    """
    if not request.user.profile.verified:
        messages.warning(request, 'Your donor account must be verified before you can post food.')
        return redirect('donor_dashboard')

    if request.method == 'POST':
        form = ListingForm(request.POST, request.FILES)
        if form.is_valid():
            listing = form.save(commit=False)
            listing.donor = request.user
            listing.save()

            # Notify and email verified NGOs within 5 km (default radius) that have a saved location.
            notify_nearby_ngos_for_listing(listing, send_email=True)

            messages.success(
                request,
                f"Food donation '{listing.food_name}' posted!",
            )
            return redirect('donor_listing_detail', listing_id=listing.id)
    else:
        form = ListingForm()

    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return render(request, 'core/donor_listing_form.html', {
        'form': form,
        'is_edit': False,
        'default_lat': settings.DEFAULT_MAP_LAT,
        'default_lng': settings.DEFAULT_MAP_LNG,
        'unread_notifications_count': unread_count,
    })


@role_required('donor')
def donor_my_listings(request):
    """
    Lists all donations posted by the logged-in Donor, with status filter tabs.

    Example:
        GET /donor/donations/?status=available -> shows active donations
    """
    now = timezone.now()
    status_filter = request.GET.get('status', 'all').strip().lower()
    listings = Listing.objects.filter(donor=request.user)

    if status_filter == 'available':
        listings = listings.filter(status='available', expires_at__gt=now)
    elif status_filter == 'expired':
        listings = listings.filter(
            Q(status='expired') | Q(status='available', expires_at__lte=now)
        )
    elif status_filter in ('claimed', 'collected', 'cancelled'):
        listings = listings.filter(status=status_filter)
    else:
        status_filter = 'all'

    listings = listings.order_by('-created_at')

    # Attach can_edit flag simply so the template stays clean and readable.
    listing_rows = []
    for item in listings:
        listing_rows.append({
            'listing': item,
            'can_modify': item.can_modify(request.user),
        })

    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return render(request, 'core/donor_my_listings.html', {
        'listing_rows': listing_rows,
        'status_filter': status_filter,
        'unread_notifications_count': unread_count,
    })


@role_required('donor')
def donor_edit_listing(request, listing_id):
    """
    Allows the owning Donor to edit a listing only while it is available and unexpired.

    Example:
        GET /donor/donations/5/edit/ -> shows pre-filled form
    """
    listing = get_object_or_404(Listing, id=listing_id, donor=request.user)

    if not listing.can_modify(request.user):
        messages.warning(
            request,
            'You can only edit a listing while it is still available and unexpired.',
        )
        return redirect('donor_listing_detail', listing_id=listing.id)

    if request.method == 'POST':
        form = ListingForm(request.POST, request.FILES, instance=listing)
        if form.is_valid():
            form.save()
            messages.success(request, 'Food donation updated successfully.')
            return redirect('donor_listing_detail', listing_id=listing.id)
    else:
        form = ListingForm(instance=listing)

    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return render(request, 'core/donor_listing_form.html', {
        'form': form,
        'listing': listing,
        'is_edit': True,
        'default_lat': listing.lat,
        'default_lng': listing.lng,
        'unread_notifications_count': unread_count,
    })


@role_required('donor')
def donor_cancel_listing(request, listing_id):
    """
    Cancels a Donor's listing (POST only) while it is available and unexpired.

    Example:
        POST /donor/donations/5/cancel/ -> sets listing.status = 'cancelled'
    """
    listing = get_object_or_404(Listing, id=listing_id, donor=request.user)

    if request.method != 'POST':
        return redirect('donor_listing_detail', listing_id=listing.id)

    if not listing.can_modify(request.user):
        messages.warning(
            request,
            'Only available, unexpired listings can be cancelled.',
        )
        return redirect('donor_listing_detail', listing_id=listing.id)

    listing.status = 'cancelled'
    listing.save()
    messages.info(request, f"Listing '{listing.food_name}' has been cancelled.")
    return redirect('donor_listing_detail', listing_id=listing.id)


@role_required('donor')
def donor_listing_detail(request, listing_id):
    """
    Shows full details of one Donor listing with a 3-step tracker (Posted, Claimed, Collected)
    and the claiming NGO's name and phone once claimed.

    Example:
        GET /donor/donations/5/ -> renders templates/core/donor_listing_detail.html
    """
    listing = get_object_or_404(Listing, id=listing_id, donor=request.user)
    claim = getattr(listing, 'claim', None)
    donor_rating = None
    ngo_rating = None
    if claim:
        donor_rating = Rating.objects.filter(claim=claim, rater=request.user).first()
        ngo_rating = Rating.objects.filter(claim=claim, rater=claim.ngo).first()
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    return render(request, 'core/donor_listing_detail.html', {
        'listing': listing,
        'claim': claim,
        'donor_rating': donor_rating,
        'ngo_rating': ngo_rating,
        'rating_form': RatingForm(),
        'can_modify': listing.can_modify(request.user),
        'default_lat': settings.DEFAULT_MAP_LAT,
        'default_lng': settings.DEFAULT_MAP_LNG,
        'unread_notifications_count': unread_count,
    })


@login_required
def profile_view(request):
    """
    Lets a logged-in Donor or NGO update their organization name, phone, address,
    and saved Leaflet map pin (lat, lng).

    Example:
        GET /profile/ -> shows profile form and map pin picker
    """
    if not hasattr(request.user, 'profile'):
        return redirect('dashboard_redirect')

    profile = request.user.profile

    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your profile and map location have been saved.')
            return redirect('profile')
    else:
        form = ProfileForm(instance=profile)

    default_lat = profile.lat if profile.lat is not None else settings.DEFAULT_MAP_LAT
    default_lng = profile.lng if profile.lng is not None else settings.DEFAULT_MAP_LNG
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    return render(request, 'core/profile.html', {
        'form': form,
        'profile': profile,
        'default_lat': default_lat,
        'default_lng': default_lng,
        'unread_notifications_count': unread_count,
    })


@role_required('ngo')
def ngo_dashboard(request):
    """
    NGO 'Available Food' page.
    Only verified NGOs with a saved location see nearby available, unexpired listings
    within 2, 5 (default), or 10 km, sorted nearest first.

    Example:
        GET /ngo/dashboard/?radius=5&q=Biryani -> shows matching food within 5 km
    """
    profile = request.user.profile
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    # Check 1: NGO must be verified by admin.
    # Check 2: NGO must have saved a map location (lat and lng).
    has_location = profile.lat is not None and profile.lng is not None
    if not profile.verified or not has_location:
        return render(request, 'core/ngo_dashboard.html', {
            'profile': profile,
            'has_location': has_location,
            'nearby_items': [],
            'map_markers': [],
            'radius_options': settings.RADIUS_OPTIONS_KM,
            'selected_radius': settings.DEFAULT_RADIUS_KM,
            'food_type_choices': FOOD_TYPE_CHOICES,
            'unread_notifications_count': unread_count,
        })

    # Read radius filter (2, 5, or 10 km) safely; fall back to default 5 km.
    try:
        selected_radius = int(request.GET.get('radius', settings.DEFAULT_RADIUS_KM))
    except (TypeError, ValueError):
        selected_radius = settings.DEFAULT_RADIUS_KM

    if selected_radius not in settings.RADIUS_OPTIONS_KM:
        selected_radius = settings.DEFAULT_RADIUS_KM

    search_query = request.GET.get('q', '').strip()
    food_type_filter = request.GET.get('food_type', '').strip()

    # Fetch only available, unexpired listings.
    now = timezone.now()
    listings = Listing.objects.filter(
        status='available',
        expires_at__gt=now,
    ).select_related('donor', 'donor__profile')

    if search_query:
        listings = listings.filter(
            Q(food_name__icontains=search_query) | Q(address__icontains=search_query)
        )

    if food_type_filter:
        listings = listings.filter(food_type=food_type_filter)

    # Calculate Haversine distance and urgency score, keeping listings within radius.
    nearby_items = []
    for item in listings:
        dist_km = haversine_distance_km(profile.lat, profile.lng, item.lat, item.lng)
        if dist_km <= selected_radius:
            nearby_items.append({
                'listing': item,
                'distance_km': round(dist_km, 2),
                'urgency_score': calculate_urgency_score(item, dist_km),
            })

    # Sort by urgency score (highest priority first).
    nearby_items.sort(key=lambda row: row['urgency_score'], reverse=True)

    # Build simple marker list for Leaflet map.
    map_markers = []
    for row in nearby_items:
        item = row['listing']
        map_markers.append({
            'id': item.id,
            'food_name': item.food_name,
            'servings': item.servings,
            'distance_km': row['distance_km'],
            'time_left': item.time_left_label(),
            'lat': item.lat,
            'lng': item.lng,
        })

    return render(request, 'core/ngo_dashboard.html', {
        'profile': profile,
        'has_location': has_location,
        'nearby_items': nearby_items,
        'map_markers': map_markers,
        'radius_options': settings.RADIUS_OPTIONS_KM,
        'selected_radius': selected_radius,
        'claim_timeout_minutes': settings.CLAIM_TIMEOUT_MINUTES,
        'search_query': search_query,
        'food_type_filter': food_type_filter,
        'food_type_choices': FOOD_TYPE_CHOICES,
        'unread_notifications_count': unread_count,
    })


@role_required('ngo')
def ngo_claim_listing(request, listing_id):
    """
    Safely claims an available, unexpired listing for the logged-in verified NGO.
    Uses transaction.atomic() + select_for_update() so two NGOs clicking Claim
    at the exact same time cannot both claim the same listing.

    Example:
        POST /ngo/claim/5/ -> creates Claim and sets listing.status = 'claimed'
    """
    if request.method != 'POST':
        return redirect('ngo_dashboard')

    profile = request.user.profile
    if not profile.verified or profile.lat is None or profile.lng is None:
        messages.warning(
            request,
            'Only verified NGOs with a saved location can claim food.',
        )
        return redirect('ngo_dashboard')

    # WHY transaction.atomic() + select_for_update():
    # If NGO A and NGO B click "Claim" at the exact same millisecond, the database
    # locks this Listing row for NGO A until the transaction finishes. NGO B waits,
    # then sees status == 'claimed' and is safely stopped instead of creating a duplicate claim.
    with transaction.atomic():
        listing = get_object_or_404(
            Listing.objects.select_for_update(),
            id=listing_id,
        )

        if listing.status != 'available' or listing.is_expired():
            messages.warning(
                request,
                'Sorry, this listing is no longer available or has already been claimed.',
            )
            return redirect('ngo_dashboard')

        if Claim.objects.filter(listing=listing).exists():
            messages.warning(request, 'This listing was just claimed by another NGO.')
            return redirect('ngo_dashboard')

        Claim.objects.create(listing=listing, ngo=request.user)
        listing.status = 'claimed'
        listing.pickup_code = generate_pickup_code()
        listing.save()

    # Send notification and email AFTER the database transaction succeeds.
    ngo_name = profile.organization_name
    ngo_phone = profile.phone
    notify_user(
        listing.donor,
        f"'{listing.food_name}' was claimed by {ngo_name} (Phone: {ngo_phone}).",
        link=reverse('donor_listing_detail', args=[listing.id]),
    )
    if listing.donor.email:
        send_safe_email(
            subject=f"Your Food Donation Was Claimed: {listing.food_name}",
            message=(
                f"Good news! {ngo_name} has claimed your listing '{listing.food_name}' "
                f"({listing.servings} servings).\n"
                f"NGO Phone: {ngo_phone}\n"
                f"Pickup Code to share at handoff: {listing.pickup_code}"
            ),
            recipient_list=[listing.donor.email],
        )

    messages.success(
        request,
        f"You claimed '{listing.food_name}'! Contact the donor and collect before expiry.",
    )
    return redirect('ngo_my_claims')


@role_required('ngo')
def ngo_my_claims(request):
    """
    Shows all listings claimed by this NGO, with the collection deadline
    and a pickup-code form to Mark Collected.

    Example:
        GET /ngo/claims/ -> renders templates/core/ngo_my_claims.html
    """
    claims = Claim.objects.filter(ngo=request.user).select_related(
        'listing',
        'listing__donor',
        'listing__donor__profile',
    ).prefetch_related('ratings').order_by('-claimed_at')

    now = timezone.now()
    claim_rows = []
    for claim in claims:
        deadline = claim.claimed_at + timedelta(minutes=settings.CLAIM_TIMEOUT_MINUTES)
        ratings_list = list(claim.ratings.all())
        user_rating = next((r for r in ratings_list if r.rater_id == request.user.id), None)
        donor_rating = next((r for r in ratings_list if r.rater_id == claim.listing.donor_id), None)
        claim_rows.append({
            'claim': claim,
            'deadline': deadline,
            'is_overdue': claim.collected_at is None and now > deadline,
            'user_rating': user_rating,
            'donor_rating': donor_rating,
        })

    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return render(request, 'core/ngo_my_claims.html', {
        'claim_rows': claim_rows,
        'rating_form': RatingForm(),
        'claim_timeout_minutes': settings.CLAIM_TIMEOUT_MINUTES,
        'unread_notifications_count': unread_count,
    })


@role_required('ngo')
def ngo_mark_collected(request, claim_id):
    """
    Marks a claimed listing as 'collected' after checking the 6-digit pickup code.

    Example:
        POST /ngo/claims/3/collect/ -> verifies pickup_code and sets status = 'collected'
    """
    if request.method != 'POST':
        return redirect('ngo_my_claims')

    claim = get_object_or_404(Claim, id=claim_id, ngo=request.user)

    if claim.listing.status != 'claimed' or claim.collected_at is not None:
        messages.info(request, 'This claim has already been marked as collected.')
        return redirect('ngo_my_claims')

    entered_code = request.POST.get('pickup_code', '').strip()
    if not claim.listing.pickup_code or entered_code != claim.listing.pickup_code:
        messages.error(
            request,
            'Incorrect pickup code. Please ask the donor for the 4-digit pickup code.',
        )
        return redirect('ngo_my_claims')

    with transaction.atomic():
        claim.collected_at = timezone.now()
        claim.save()
        claim.listing.status = 'collected'
        claim.listing.save()

    # Notify the donor that their food has been collected.
    ngo_name = request.user.profile.organization_name
    notify_user(
        claim.listing.donor,
        f"'{claim.listing.food_name}' ({claim.listing.servings} servings) has been collected by {ngo_name}!",
        link=reverse('donor_listing_detail', args=[claim.listing.id]),
    )

    messages.success(
        request,
        f"Marked '{claim.listing.food_name}' as collected! Thank you for rescuing {claim.listing.servings} meals.",
    )
    return redirect('ngo_my_claims')


@login_required
def rate_claim(request, claim_id):
    """
    Allows the claiming NGO to rate food quality (1-5 + optional comment) or the
    listing Donor to rate the NGO's punctuality (1-5 + optional comment), only once
    and only after the claim has been collected.
    """
    claim = get_object_or_404(
        Claim.objects.select_related('listing', 'listing__donor', 'ngo'),
        id=claim_id,
    )

    is_ngo = request.user == claim.ngo
    is_donor = request.user == claim.listing.donor
    if not (is_ngo or is_donor):
        return HttpResponseForbidden('You are not allowed to rate this claim.')

    redirect_target = (
        redirect('ngo_my_claims')
        if is_ngo
        else redirect('donor_listing_detail', listing_id=claim.listing.id)
    )

    if request.method != 'POST':
        return redirect_target

    if claim.collected_at is None or claim.listing.status != 'collected':
        messages.warning(
            request,
            'You can only rate a claim after the food has been collected.',
        )
        return redirect_target

    if Rating.objects.filter(claim=claim, rater=request.user).exists():
        messages.info(request, 'You have already rated this handoff.')
        return redirect_target

    ratee = claim.listing.donor if is_ngo else claim.ngo
    form = RatingForm(request.POST)
    if form.is_valid():
        rating = form.save(commit=False)
        rating.claim = claim
        rating.rater = request.user
        rating.ratee = ratee
        rating.save()

        rater_name = (
            request.user.profile.organization_name
            if hasattr(request.user, 'profile')
            else request.user.username
        )
        notify_link = (
            reverse('donor_listing_detail', args=[claim.listing.id])
            if is_ngo
            else reverse('ngo_my_claims')
        )
        notify_user(
            ratee,
            f"{rater_name} rated '{claim.listing.food_name}': {rating.score}/5.",
            link=notify_link,
        )
        messages.success(request, 'Thank you for submitting your rating!')
    else:
        messages.error(request, 'Please select a valid rating between 1 and 5.')

    return redirect_target


@login_required
def notifications_view(request):
    """
    Displays all notifications for the logged-in user and marks unread ones as read.

    Example:
        GET /notifications/ -> shows notifications and sets is_read=True
    """
    notifications_list = list(
        Notification.objects.filter(user=request.user).order_by('-created_at')
    )
    # Mark all unread notifications as read when opening this page.
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)

    return render(request, 'core/notifications.html', {
        'notifications_list': notifications_list,
        'unread_notifications_count': 0,
    })


def impact_view(request):
    """
    Public Impact page showing real database counters (Meals Saved, Donors, Verified NGOs)
    and a 6-month Chart.js line chart of meals saved (0 when empty).

    Example:
        GET /impact/ -> renders templates/core/impact.html
    """
    # Real meals saved = sum of servings on COLLECTED listings only.
    meals_result = Listing.objects.filter(status='collected').aggregate(total=Sum('servings'))
    meals_saved = meals_result['total'] or 0
    donor_count = Profile.objects.filter(role='donor', verified=True).count()
    ngo_count = Profile.objects.filter(role='ngo', verified=True).count()

    # Build the last 6 calendar months (oldest first -> current month last).
    local_now = timezone.localtime(timezone.now())
    current_year = local_now.year
    current_month = local_now.month

    months = []
    for offset in range(5, -1, -1):
        month_num = current_month - offset
        year_num = current_year
        while month_num <= 0:
            month_num += 12
            year_num -= 1
        months.append((year_num, month_num))

    # Month short names for Chart.js labels.
    month_names = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    chart_labels = []
    chart_data = []

    collected_listings = Listing.objects.filter(status='collected').select_related('claim')

    for year_num, month_num in months:
        chart_labels.append(f"{month_names[month_num]} {year_num}")
        month_servings = 0

        for item in collected_listings:
            # Use claim.collected_at if present; fall back to listing.created_at.
            if hasattr(item, 'claim') and item.claim.collected_at is not None:
                event_time = timezone.localtime(item.claim.collected_at)
            else:
                event_time = timezone.localtime(item.created_at)

            if event_time.year == year_num and event_time.month == month_num:
                month_servings += item.servings

        chart_data.append(month_servings)

    # Use the sidebar layout for logged-in Donors/NGOs, or public navbar for visitors.
    if request.user.is_authenticated and hasattr(request.user, 'profile'):
        base_layout = 'layouts/app.html'
        unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    else:
        base_layout = 'layouts/public.html'
        unread_count = 0

    return render(request, 'core/impact.html', {
        'base_layout': base_layout,
        'meals_saved': meals_saved,
        'donor_count': donor_count,
        'ngo_count': ngo_count,
        'chart_labels': chart_labels,
        'chart_data': chart_data,
        'unread_notifications_count': unread_count,
        'contact_email': settings.CONTACT_EMAIL,
        'contact_phone': settings.CONTACT_PHONE,
    })


@login_required
def manage_ngos(request):
    """
    In-site Admin NGO verification page (/manage/ngos/).
    Only staff or superuser accounts can view or POST approve/reject actions.
    """
    if not (request.user.is_staff or request.user.is_superuser):
        messages.error(request, 'Access denied. Only staff/admin accounts can verify NGOs.')
        return redirect('dashboard_redirect')

    tab = request.GET.get('tab', 'pending').strip().lower()
    if tab not in ('pending', 'approved', 'rejected'):
        tab = 'pending'

    if request.method == 'POST':
        profile_id = request.POST.get('profile_id')
        action = request.POST.get('action', '').strip().lower()
        next_tab = request.POST.get('tab', tab).strip().lower()
        if next_tab not in ('pending', 'approved', 'rejected'):
            next_tab = 'pending'

        ngo_profile = get_object_or_404(Profile, id=profile_id, role='ngo')

        if action == 'approve':
            set_profile_approval_status(ngo_profile, 'approved')
            notify_user(
                ngo_profile.user,
                'Your NGO account has been approved! You can now browse and claim nearby food.',
                link=reverse('ngo_dashboard'),
            )
            send_safe_email(
                subject='NGO Account Approved — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Good news! Your NGO account has been approved by our admin team.\n"
                    f"You can now log in, pin your location, and claim nearby surplus food donations.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.success(request, f"{ngo_profile.organization_name} has been approved.")
        elif action == 'reject':
            set_profile_approval_status(ngo_profile, 'rejected')
            notify_user(
                ngo_profile.user,
                'Your NGO verification request was rejected. Your account remains active; please contact admin for details.',
                link=reverse('profile'),
            )
            send_safe_email(
                subject='NGO Verification Update — Surplus Food Connect',
                message=(
                    f"Hello {ngo_profile.organization_name},\n\n"
                    f"Your NGO verification request was not approved at this time.\n"
                    f"Your account has been kept active; please update your profile details or contact support.\n"
                ),
                recipient_list=[ngo_profile.user.email],
            )
            messages.info(request, f"{ngo_profile.organization_name} has been marked as rejected.")

        return redirect(f"{reverse('manage_ngos')}?tab={next_tab}")

    ngo_qs = Profile.objects.filter(role='ngo').select_related('user').order_by('-user__date_joined')
    pending_count = ngo_qs.filter(approval_status='pending').count()
    approved_count = ngo_qs.filter(approval_status='approved').count()
    rejected_count = ngo_qs.filter(approval_status='rejected').count()
    ngos = ngo_qs.filter(approval_status=tab)
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    return render(request, 'core/manage_ngos.html', {
        'tab': tab,
        'ngos': ngos,
        'pending_count': pending_count,
        'approved_count': approved_count,
        'rejected_count': rejected_count,
        'default_lat': settings.DEFAULT_MAP_LAT,
        'default_lng': settings.DEFAULT_MAP_LNG,
        'unread_notifications_count': unread_count,
    })
