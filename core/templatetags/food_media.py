"""
core/templatetags/food_media.py
Template helpers for listing photos, default food-type images in static/img/,
and green-gradient icon placeholders when local photo files are not added yet.
"""

from django import template
from django.conf import settings
from django.templatetags.static import static

register = template.Library()

# Exact static/img/ filenames for each food type (each under 300 KB).
FOOD_TYPE_IMAGES = {
    'Cooked Meals': 'food-cooked-meals.jpg',
    'Biryani/Pulao': 'food-biryani.jpg',
    'Roti/Chapati and Sabzi': 'food-roti-sabzi.jpg',
    'Breakfast Items': 'food-breakfast.jpg',
    'Snacks and Bakery': 'food-snacks.jpg',
    'Sweets and Desserts': 'food-sweets.jpg',
    'Fruits and Vegetables': 'food-fruits-veg.jpg',
    'Packaged/Dry Ration': 'food-dry-ration.jpg',
    'Other': 'food-other.jpg',
}

# Bootstrap icon shown inside the green-gradient placeholder until photos are added.
FOOD_TYPE_ICONS = {
    'Cooked Meals': 'bi-bowl-hot-fill',
    'Biryani/Pulao': 'bi-bowl-hot-fill',
    'Roti/Chapati and Sabzi': 'bi-egg-fried',
    'Breakfast Items': 'bi-cup-hot-fill',
    'Snacks and Bakery': 'bi-cake2-fill',
    'Sweets and Desserts': 'bi-gift-fill',
    'Fruits and Vegetables': 'bi-basket2-fill',
    'Packaged/Dry Ration': 'bi-box-seam-fill',
    'Other': 'bi-basket2-fill',
}


@register.simple_tag
def hero_image_url():
    """Returns /static/img/hero.jpg if the file exists in static/img/, else empty string."""
    hero_path = settings.BASE_DIR / 'static' / 'img' / 'hero.jpg'
    if hero_path.is_file():
        return static('img/hero.jpg')
    return ''


@register.simple_tag
def listing_image_url(listing):
    """
    Returns the uploaded listing photo URL if present; otherwise returns the default
    food-type image URL from static/img/ if that file exists, else empty string.
    """
    if listing and getattr(listing, 'photo', None):
        try:
            return listing.photo.url
        except ValueError:
            pass

    food_type = getattr(listing, 'food_type', '') if listing else ''
    filename = FOOD_TYPE_IMAGES.get(food_type, 'food-other.jpg')
    img_path = settings.BASE_DIR / 'static' / 'img' / filename
    if img_path.is_file():
        return static(f'img/{filename}')
    return ''


@register.filter
def food_type_icon(food_type):
    """Returns a Bootstrap Icon class for the given food_type."""
    return FOOD_TYPE_ICONS.get(food_type, 'bi-bowl-hot-fill')
