"""
core/forms.py
Simple Django forms for user signup and login.
"""

from django import forms
from django.contrib.auth.models import User


class SignupForm(forms.Form):
    """
    Registration form for both Donors and NGOs.
    NGOs must also provide organization_name and address.

    Example:
        >>> form = SignupForm(data={...}, role='ngo')
        >>> form.is_valid()
    """

    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Full Name'}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Email Address'}),
    )
    phone = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Phone Number'}),
    )
    organization_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': 'Organization / Hotel / NGO Name'}
        ),
    )
    address = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Street, Area, City'}
        ),
    )
    password = forms.CharField(
        min_length=8,
        widget=forms.PasswordInput(
            attrs={'class': 'form-control', 'placeholder': 'Password (min 8 characters)'}
        ),
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={'class': 'form-control', 'placeholder': 'Confirm Password'}
        ),
    )

    def __init__(self, *args, role='donor', **kwargs):
        super().__init__(*args, **kwargs)
        self.role = role

    def clean_email(self):
        """
        Normalizes the email to lowercase and checks it is not already registered.

        Example:
            >>> form.clean_email()
            'asha@example.com'
        """
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(username=email).exists() or User.objects.filter(email=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean(self):
        """
        Verifies matching passwords and ensures NGOs enter organization name and address.

        Example:
            >>> form.clean()
        """
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', 'Passwords do not match.')

        if self.role == 'ngo':
            if not cleaned_data.get('organization_name', '').strip():
                self.add_error('organization_name', 'NGOs must enter an organization name.')
            if not cleaned_data.get('address', '').strip():
                self.add_error('address', 'NGOs must enter an address.')

        return cleaned_data


class LoginForm(forms.Form):
    """
    Simple email + password login form.

    Example:
        >>> form = LoginForm(data={'email': 'a@b.com', 'password': 'secret'})
    """

    email = forms.EmailField(
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Enter your email'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={'class': 'form-control', 'placeholder': 'Enter your password', 'id': 'login-password'}
        ),
    )
