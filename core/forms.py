"""
core/forms.py
Simple Django forms for user signup and login.
"""

from django import forms
from django.contrib.auth.models import User
from .models import Listing, Profile, Rating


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


class ListingForm(forms.ModelForm):
    """
    Form for Donors to create or edit a surplus food listing.
    Validates that expires_at is in the future and a map pin (lat, lng) is selected.

    Example:
        >>> form = ListingForm(data={...})
        >>> form.is_valid()
    """

    # Override lat and lng so they render as hidden inputs filled by the Leaflet map.
    lat = forms.FloatField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_lat'}),
    )
    lng = forms.FloatField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_lng'}),
    )
    expires_at = forms.DateTimeField(
        input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(
            attrs={'class': 'form-control', 'type': 'datetime-local'},
            format='%Y-%m-%dT%H:%M',
        ),
    )

    class Meta:
        model = Listing
        fields = [
            'food_name',
            'food_type',
            'description',
            'quantity_text',
            'servings',
            'expires_at',
            'address',
            'photo',
            'lat',
            'lng',
        ]
        widgets = {
            'food_name': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'e.g. Veg Biryani'}
            ),
            'food_type': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 2,
                    'placeholder': 'e.g. Freshly prepared, vegetarian, packed in clean containers',
                }
            ),
            'quantity_text': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'e.g. 50 plates or 3 large trays'}
            ),
            'servings': forms.NumberInput(
                attrs={'class': 'form-control', 'min': 1, 'placeholder': 'Estimated people served'}
            ),
            'address': forms.Textarea(
                attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Pickup address / landmark'}
            ),
            'photo': forms.ClearableFileInput(
                attrs={'class': 'form-control', 'accept': '.jpg,.jpeg,.png,image/jpeg,image/png'}
            ),
        }

    def clean_servings(self):
        """
        Ensures servings is at least 1.

        Example:
            >>> form.clean_servings()
            25
        """
        servings = self.cleaned_data.get('servings')
        if servings is None or servings < 1:
            raise forms.ValidationError('Servings must be at least 1.')
        return servings

    def clean_photo(self):
        """
        Validates optional listing photo: must be JPG or PNG and under 2 MB.
        """
        from pathlib import Path
        from django.core.files.uploadedfile import UploadedFile
        from PIL import Image, UnidentifiedImageError

        photo = self.cleaned_data.get('photo')
        if not photo or not isinstance(photo, UploadedFile):
            return photo

        max_bytes = 2 * 1024 * 1024
        if photo.size > max_bytes:
            raise forms.ValidationError('Photo must be under 2 MB.')

        ext = Path(photo.name).suffix.lower()
        if ext not in ('.jpg', '.jpeg', '.png'):
            raise forms.ValidationError('Only JPG and PNG images are allowed.')

        try:
            photo.seek(0)
            with Image.open(photo) as img:
                img_format = (img.format or '').upper()
            photo.seek(0)
        except (UnidentifiedImageError, OSError):
            raise forms.ValidationError('Please upload a valid JPG or PNG image file.')

        if img_format not in ('JPEG', 'PNG'):
            raise forms.ValidationError('Only JPG and PNG images are allowed.')

        return photo

    def clean_expires_at(self):
        """
        Ensures the best-before / expiry time is strictly in the future.

        Example:
            >>> form.clean_expires_at()
        """
        from django.utils import timezone

        expires_at = self.cleaned_data.get('expires_at')
        if expires_at is not None and expires_at <= timezone.now():
            raise forms.ValidationError('Expiry date and time must be in the future.')
        return expires_at

    def clean(self):
        """
        Checks that the donor clicked the map to drop a pickup pin (lat and lng).

        Example:
            >>> form.clean()
        """
        cleaned_data = super().clean()
        lat = cleaned_data.get('lat')
        lng = cleaned_data.get('lng')

        if lat is None or lng is None:
            raise forms.ValidationError(
                'Please click on the map (or use your current location) to drop a pickup pin.'
            )

        return cleaned_data


class ProfileForm(forms.ModelForm):
    """
    Form for NGOs and Donors to update organization name, phone, address, and map pin.

    Example:
        >>> form = ProfileForm(data={...}, instance=profile)
        >>> form.is_valid()
    """

    lat = forms.FloatField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_lat'}),
    )
    lng = forms.FloatField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_lng'}),
    )

    class Meta:
        model = Profile
        fields = ['organization_name', 'phone', 'address', 'lat', 'lng']
        widgets = {
            'organization_name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def clean(self):
        """
        Requires a saved map pin (lat and lng) when saving the profile.

        Example:
            >>> form.clean()
        """
        cleaned_data = super().clean()
        lat = cleaned_data.get('lat')
        lng = cleaned_data.get('lng')

        if lat is None or lng is None:
            raise forms.ValidationError(
                'Please click on the map (or use your current location) to pin your location.'
            )
        return cleaned_data


class RatingForm(forms.ModelForm):
    """
    Form for NGOs (food quality) and Donors (NGO punctuality) to submit a
    1-to-5 star rating and optional comment after collection.
    """

    score = forms.TypedChoiceField(
        choices=[(i, f"{i} ★") for i in range(5, 0, -1)],
        coerce=int,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'}),
    )

    class Meta:
        model = Rating
        fields = ['score', 'comment']
        widgets = {
            'comment': forms.Textarea(attrs={
                'class': 'form-control form-control-sm',
                'rows': 2,
                'placeholder': 'Optional comment...',
            }),
        }
