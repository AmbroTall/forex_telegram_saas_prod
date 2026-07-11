import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get('SECRET_KEY', 'django-insecure-change-in-production-immediately')
DEBUG = os.environ.get('DEBUG', 'True') == 'True'
ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1,0.0.0.0').split(',')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'django.contrib.sitemaps',
    'core',
    'signals',
    'subscriptions',
    'telegram_bot',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'fxpulse.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.debug',
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]

WSGI_APPLICATION = 'fxpulse.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('DB_NAME', 'fxpulse'),
        'USER': os.environ.get('DB_USER', 'fxpulse'),
        'PASSWORD': os.environ.get('DB_PASSWORD', 'fxpulse123'),
        'HOST': os.environ.get('DB_HOST', 'db'),
        'PORT': os.environ.get('DB_PORT', '5432'),
    }
}

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Nairobi'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CELERY_BROKER_URL = os.environ.get('REDIS_URL', 'redis://redis:6379/0')
CELERY_RESULT_BACKEND = os.environ.get('REDIS_URL', 'redis://redis:6379/0')

from celery.schedules import crontab
CELERY_BEAT_SCHEDULE = {
    'sync-myfxbook-signals-hourly': {
        'task': 'signals.tasks.sync_myfxbook_signals_task',
        'schedule': crontab(minute=0),
    },
    'sync-zulutrade-signals': {
        'task': 'signals.tasks.sync_zulutrade_signals_task',
        'schedule': crontab(minute='*/5'),
    },
}

MYFXBOOK_EMAIL = os.environ.get('MYFXBOOK_EMAIL', '')
MYFXBOOK_PASSWORD = os.environ.get('MYFXBOOK_PASSWORD', '')
SIGNAL_MIN_WIN_RATE = float(os.environ.get('SIGNAL_MIN_WIN_RATE', '65'))

ZULUTRADE_CLIENT_ID = os.environ.get('ZULUTRADE_CLIENT_ID', '')
ZULUTRADE_CLIENT_SECRET = os.environ.get('ZULUTRADE_CLIENT_SECRET', '')
ZULUTRADE_USERNAME = os.environ.get('ZULUTRADE_USERNAME', '')
ZULUTRADE_PASSWORD = os.environ.get('ZULUTRADE_PASSWORD', '')
ZULUTRADE_REFRESH_TOKEN = os.environ.get('ZULUTRADE_REFRESH_TOKEN', '')

TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_FREE_CHANNEL = os.environ.get('TELEGRAM_FREE_CHANNEL', '@fxpulse_free')
TELEGRAM_VIP_CHANNEL = os.environ.get('TELEGRAM_VIP_CHANNEL', '@fxpulse_vip')

LOGIN_URL = '/auth/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/'
