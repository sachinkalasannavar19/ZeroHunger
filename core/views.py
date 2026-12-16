"""
core/views.py
Function-based views for Surplus Food Connect.
Handles public landing page, role selection, signup, login, role redirects,
and placeholder Donor/NGO dashboards.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Sum
from django.shortcuts import redirect, render
from .decorators import role_required
from .forms import LoginForm, SignupForm
from .models import Listing, Notification, Profile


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

            Profile.objects.create(
                user=user,
                role=role,
                organization_name=org_name,
                phone=form.cleaned_data['phone'].strip(),
                address=form.cleaned_data.get('address', '').strip(),
                verified=is_verified,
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
        'contact_email': settings.CONTACT_EMAIL,
        'contact_phone': settings.CONTACT_PHONE,
    })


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
    Placeholder Donor Dashboard (expanded in Phase 3 & 5).

    Example:
        GET /donor/dashboard/ -> renders templates/core/donor_dashboard.html
    """
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return render(request, 'core/donor_dashboard.html', {
        'unread_notifications_count': unread_count,
    })


@role_required('ngo')
def ngo_dashboard(request):
    """
    Placeholder NGO Dashboard (shows 'Verification pending' banner until approved).

    Example:
        GET /ngo/dashboard/ -> renders templates/core/ngo_dashboard.html
    """
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    return render(request, 'core/ngo_dashboard.html', {
        'unread_notifications_count': unread_count,
    })
