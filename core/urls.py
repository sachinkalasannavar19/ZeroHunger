"""
core/urls.py
URL routes for the 'core' app: public pages, authentication, password reset, and dashboards.
"""

from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    # Public landing page and public Impact page
    path('', views.home, name='home'),
    path('impact/', views.impact_view, name='impact'),

    # Role selection, signup, login, logout
    path('choose-role/', views.choose_role, name='choose_role'),
    path('signup/', views.signup_view, name='signup'),
    path('login/', views.login_view, name='login'),
    path('demo-login/', views.demo_quick_login, name='demo_quick_login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),

    # Role-based redirect and dashboards
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('donor/dashboard/', views.donor_dashboard, name='donor_dashboard'),
    path('donor/donate/', views.donor_add_listing, name='donor_add_listing'),
    path('donor/donations/', views.donor_my_listings, name='donor_my_listings'),
    path('donor/donations/<int:listing_id>/', views.donor_listing_detail, name='donor_listing_detail'),
    path('donor/donations/<int:listing_id>/edit/', views.donor_edit_listing, name='donor_edit_listing'),
    path('donor/donations/<int:listing_id>/cancel/', views.donor_cancel_listing, name='donor_cancel_listing'),
    path('ngo/dashboard/', views.ngo_dashboard, name='ngo_dashboard'),
    path('ngo/claim/<int:listing_id>/', views.ngo_claim_listing, name='ngo_claim_listing'),
    path('ngo/claims/', views.ngo_my_claims, name='ngo_my_claims'),
    path('ngo/claims/<int:claim_id>/collect/', views.ngo_mark_collected, name='ngo_mark_collected'),
    path('claims/<int:claim_id>/rate/', views.rate_claim, name='rate_claim'),
    path('notifications/', views.notifications_view, name='notifications'),
    path('profile/', views.profile_view, name='profile'),
    path('manage/ngos/', views.manage_ngos, name='manage_ngos'),
    path('manage/food/', views.manage_food, name='manage_food'),

    # Built-in Django password reset flow (emails print to terminal with console backend)
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='core/password_reset_form.html',
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='core/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='core/password_reset_confirm.html',
        ),
        name='password_reset_confirm',
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='core/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
]
