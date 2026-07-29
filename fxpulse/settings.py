import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get('SECRET_KEY', 'django-insecure-change-in-production-immediately')
DEBUG = os.environ.get('DEBUG', 'True') == 'True'
ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1,0.0.0.0').split(',')
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',') if o]

# Only meaningful once DEBUG=False for a real deploy behind HTTPS — enabling
# SECURE_SSL_REDIRECT/HSTS before TLS is actually terminated would lock out
# every request, so these stay off in local/dev (DEBUG=True) by design.
# SECURE_HSTS_SECONDS starts conservative (1 hour, no preload) rather than
# the usual 1-year/preload recommendation — ramp it up only after confirming
# HTTPS works reliably on the real domain, since HSTS is effectively
# irreversible for clients that already cached it.
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = 3600
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False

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

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# EmailOrUsernameModelBackend first so the login form's one 'username' field
# also accepts an email address; ModelBackend stays as a fallback (also
# covers the admin login, which authenticates the same way).
AUTHENTICATION_BACKENDS = [
    'core.auth_backends.EmailOrUsernameModelBackend',
    'django.contrib.auth.backends.ModelBackend',
]

CELERY_BROKER_URL = os.environ.get('REDIS_URL', 'redis://redis:6379/0')
CELERY_RESULT_BACKEND = os.environ.get('REDIS_URL', 'redis://redis:6379/0')
# Without this, Celery Beat interprets crontab hours as UTC — the FOMO
# schedule below is meant as "morning"/"evening" for a Nairobi audience.
CELERY_TIMEZONE = TIME_ZONE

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
    'sync-zulutrade-closed-trades': {
        'task': 'signals.tasks.sync_zulutrade_closed_trades_task',
        'schedule': crontab(minute='*/5'),
    },
    'fomo-promo-morning': {
        'task': 'telegram_bot.tasks.send_fomo_message_task',
        'schedule': crontab(hour=7, minute=30),
    },
    'fomo-promo-evening': {
        'task': 'telegram_bot.tasks.send_fomo_message_task',
        'schedule': crontab(hour=19, minute=30),
    },
    'verify-pending-payments': {
        'task': 'subscriptions.tasks.verify_pending_payments_task',
        'schedule': crontab(minute='*/2'),
    },
    'poll-telegram-updates': {
        'task': 'telegram_bot.tasks.poll_updates_task',
        'schedule': crontab(minute='*/1'),
    },
    'send-renewal-reminders': {
        'task': 'subscriptions.tasks.send_renewal_reminders_task',
        'schedule': crontab(hour=9, minute=0),
    },
    'send-promo-campaign': {
        # Daily, not weekly — the burst-then-monthly cadence in
        # core.tasks.send_promo_campaign_task needs day-level granularity to
        # land its first 3 emails within a week; most days it just finds no
        # one due yet.
        'task': 'core.tasks.send_promo_campaign_task',
        'schedule': crontab(hour=10, minute=0),
    },
}

MYFXBOOK_EMAIL = os.environ.get('MYFXBOOK_EMAIL', '')
MYFXBOOK_PASSWORD = os.environ.get('MYFXBOOK_PASSWORD', '')
SIGNAL_MIN_WIN_RATE = float(os.environ.get('SIGNAL_MIN_WIN_RATE', '65'))

PAYSTACK_SECRET_KEY = os.environ.get('PAYSTACK_SECRET_KEY', '')
# Used only to compute the KES amount charged when a Kenyan payer picks
# M-Pesa at checkout — the site's displayed/headline price stays $10 either
# way. Static rather than a live FX API by design (no such integration
# exists yet); update periodically so the KES charge doesn't drift far from
# the real rate.
USD_TO_KES_RATE = float(os.environ.get('USD_TO_KES_RATE', '130'))

ZULUTRADE_CLIENT_ID = os.environ.get('ZULUTRADE_CLIENT_ID', '')
ZULUTRADE_CLIENT_SECRET = os.environ.get('ZULUTRADE_CLIENT_SECRET', '')
ZULUTRADE_USERNAME = os.environ.get('ZULUTRADE_USERNAME', '')
ZULUTRADE_PASSWORD = os.environ.get('ZULUTRADE_PASSWORD', '')
ZULUTRADE_REFRESH_TOKEN = os.environ.get('ZULUTRADE_REFRESH_TOKEN', '')

# Used to build absolute links (e.g. the VIP CTA in marketing Telegram posts)
# from Celery tasks, which have no request object to derive a host from.
SITE_URL = os.environ.get('SITE_URL', 'http://localhost:8000')

TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_FREE_CHANNEL = os.environ.get('TELEGRAM_FREE_CHANNEL', '@fxpulse_free')
TELEGRAM_VIP_CHANNEL = os.environ.get('TELEGRAM_VIP_CHANNEL', '@fxpulse_vip')

EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_USE_SSL = os.environ.get('EMAIL_USE_SSL', 'False') == 'True'
# Each sender address below is its OWN authenticated mailbox on the relay —
# not one account sending-as four addresses — so there's no single global
# EMAIL_HOST_USER/PASSWORD. core.emails picks the matching pair per send
# (see _connection_for) based on which *_EMAIL setting is used as from_email.
NOREPLY_USER = os.environ.get('NOREPLY_USER', '')
NOREPLY_PASS = os.environ.get('NOREPLY_PASS', '')
SUPPORT_USER = os.environ.get('SUPPORT_USER', '')
SUPPORT_PASS = os.environ.get('SUPPORT_PASS', '')
BILLING_USER = os.environ.get('BILLING_USER', '')
BILLING_PASS = os.environ.get('BILLING_PASS', '')
UPDATES_USER = os.environ.get('UPDATES_USER', '')
UPDATES_PASS = os.environ.get('UPDATES_PASS', '')
# Kept as the connection-level default (Django's generic send_mail/mail_admins
# fall back to these if ever called without an explicit connection) — every
# call site in this codebase goes through core.emails._send, which always
# requests an explicit per-mailbox connection instead of relying on this.
EMAIL_HOST_USER = NOREPLY_USER
EMAIL_HOST_PASSWORD = NOREPLY_PASS
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'FX Pulse <no-reply@fxpulse.local>')
# Contact-Us submissions land here — a real monitored inbox, unlike
# DEFAULT_FROM_EMAIL which is a no-reply sender for automated mail.
SUPPORT_EMAIL = os.environ.get('SUPPORT_EMAIL', 'support@fxpulse.local')
# Payment receipts + subscription renewal/overdue reminders — kept separate
# from DEFAULT_FROM_EMAIL so billing mail reads as trustworthy/distinct from
# generic no-reply traffic.
BILLING_EMAIL = os.environ.get('BILLING_EMAIL', 'billing@fxpulse.local')
# The only sender that ever carries marketing content (promo nudges to
# unconverted free users) — kept separate so a spam complaint or poor
# engagement here can't drag down deliverability for transactional mail
# (password resets, receipts) sharing DEFAULT_FROM_EMAIL/BILLING_EMAIL.
UPDATES_EMAIL = os.environ.get('UPDATES_EMAIL', 'updates@fxpulse.local')
# Falls back to the console backend (prints emails to the server log) until EMAIL_HOST
# is configured, so registration/password-reset flows work in dev without real SMTP.
#
# EMAIL_SKIP_TLS_VERIFY: only needed for relays presenting a self-signed cert
# (see core.email_backend.InsecureTLSEmailBackend for the tradeoff). Resend
# has a valid cert, so this stays False in normal operation.
EMAIL_SKIP_TLS_VERIFY = os.environ.get('EMAIL_SKIP_TLS_VERIFY', 'False') == 'True'
# Signing secret for Resend's inbound-email webhook (Resend dashboard ->
# Webhooks -> the "whsec_..." value) — verified in core.inbound_webhook.
RESEND_WEBHOOK_SECRET = os.environ.get('RESEND_WEBHOOK_SECRET', '')
if not EMAIL_HOST:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
elif EMAIL_SKIP_TLS_VERIFY:
    EMAIL_BACKEND = 'core.email_backend.InsecureTLSEmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'

LOGIN_URL = '/auth/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/'
