"""
config/settings.py
Main Django configuration file for Surplus Food Connect.
Reads secrets and environment-specific settings from the .env file so no passwords live in code.
"""

import importlib.util
import os
from pathlib import Path
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Load variables from the .env file located in the project root folder.
load_dotenv(BASE_DIR / '.env')


# ==============================================================================
# CORE SECURITY & ENVIRONMENT SETTINGS (read from .env)
# ==============================================================================

# Secret key used by Django for sessions, CSRF tokens, and password reset links.
SECRET_KEY = os.getenv('SECRET_KEY', 'dev-insecure-fallback-key-set-in-env')

# Debug mode shows detailed error pages during development (keep False in production).
DEBUG = os.getenv('DEBUG', 'True').strip().lower() == 'true'

# List of host/domain names allowed to serve this Django site.
raw_allowed_hosts = os.getenv('ALLOWED_HOSTS', '127.0.0.1,localhost')
ALLOWED_HOSTS = [host.strip() for host in raw_allowed_hosts.split(',') if host.strip()]

render_host = os.getenv('RENDER_EXTERNAL_HOSTNAME', '').strip()
railway_host = os.getenv('RAILWAY_PUBLIC_DOMAIN', '').strip()
pa_host = os.getenv('PYTHONANYWHERE_DOMAIN', '').strip() or os.getenv('PYTHONANYWHERE_SITE', '').strip()
for extra_host in (render_host, railway_host, pa_host):
    if extra_host and extra_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(extra_host)

raw_csrf_origins = os.getenv('CSRF_TRUSTED_ORIGINS', '')
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in raw_csrf_origins.split(',') if origin.strip()]
for extra_host in (render_host, railway_host, pa_host):
    if extra_host:
        origin = f"https://{extra_host}"
        if origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(origin)


# ==============================================================================
# INSTALLED APPS & MIDDLEWARE
# ==============================================================================

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Our single project app that holds all models, views, forms, and templates.
    'core',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    *(
        ['whitenoise.middleware.WhiteNoiseMiddleware']
        if importlib.util.find_spec('whitenoise') is not None
        else []
    ),
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # Tell Django to look inside the top-level 'templates/' folder first.
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.admin_pending_ngos_count',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# ==============================================================================
# DATABASE SETTINGS (MySQL 8.0 via PyMySQL, with SQLite fallback flag)
# ==============================================================================

# If USE_SQLITE=True in .env (or if .env is not created yet), use local SQLite.
USE_SQLITE = os.getenv('USE_SQLITE', 'True').strip().lower() == 'true'

if USE_SQLITE:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.mysql',
            'NAME': os.getenv('DB_NAME') or os.getenv('MYSQLDATABASE', 'surplus_food_connect'),
            'USER': os.getenv('DB_USER') or os.getenv('MYSQLUSER', 'root'),
            'PASSWORD': os.getenv('DB_PASSWORD') or os.getenv('MYSQLPASSWORD', ''),
            'HOST': os.getenv('DB_HOST') or os.getenv('MYSQLHOST', 'localhost'),
            'PORT': os.getenv('DB_PORT') or os.getenv('MYSQLPORT', '3306'),
            'OPTIONS': {
                # Use utf8mb4 so emojis and special characters save safely in MySQL.
                'charset': 'utf8mb4',
            },
        }
    }


# ==============================================================================
# PASSWORD VALIDATION
# ==============================================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# ==============================================================================
# INTERNATIONALIZATION & TIMEZONE
# ==============================================================================

LANGUAGE_CODE = 'en-us'

# Use Indian Standard Time so listing expiry times match local time in Koppal.
TIME_ZONE = 'Asia/Kolkata'

USE_I18N = True
USE_TZ = True


# ==============================================================================
# STATIC FILES (CSS, JavaScript) & MEDIA FILES (Uploaded Food Photos)
# ==============================================================================

STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'


# ==============================================================================
# EMAIL SETTINGS (Console backend prints emails in terminal during development)
# ==============================================================================

EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True').strip().lower() == 'true'
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'noreply@surplusfoodconnect.local')


# ==============================================================================
# SURPLUS FOOD CONNECT - BUSINESS & MAP SETTINGS (Change values here)
# ==============================================================================

# Password read from .env when creating demo/seed accounts in later phases.
DEMO_PASSWORD = os.getenv('DEMO_PASSWORD', '')

# Quick-login buttons on /login/ for local demos only. Active ONLY when BOTH this and DEBUG are True.
DEMO_QUICK_LOGIN = os.getenv('DEMO_QUICK_LOGIN', 'False').strip().lower() == 'true'

# Search radius choices (in kilometres) shown to NGOs, and the default radius.
DEFAULT_RADIUS_KM = 5
RADIUS_OPTIONS_KM = [2, 5, 10]

# Default map center: Government Engineering College, Talakal, Koppal, Karnataka.
DEFAULT_MAP_LAT = 15.3692
DEFAULT_MAP_LNG = 76.0044

# Send origin on cross-origin requests so OpenStreetMap tile servers accept our requests.
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

# How long (in minutes) an NGO has to collect food after claiming before the claim is released.
CLAIM_TIMEOUT_MINUTES = 60

# Weights used to sort NGO listings by urgency (higher score = shown first).
URGENCY_WEIGHTS = {
    'time_left': 3.0,   # Points per hour closer to expiry (within a 6-hour window)
    'distance': 2.0,    # Penalty points per kilometre away
    'servings': 0.2,    # Bonus points per serving
}

# Authentication redirect URLs (used by @login_required and Django auth views).
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard_redirect'
LOGOUT_REDIRECT_URL = 'home'

# Public contact info shown on the landing page and footer (read from .env).
CONTACT_EMAIL = os.getenv('CONTACT_EMAIL', 'support@surplusfoodconnect.local')
CONTACT_PHONE = os.getenv('CONTACT_PHONE', '+91 98765 43210')
