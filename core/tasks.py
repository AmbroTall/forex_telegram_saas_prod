from celery import shared_task
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta

from subscriptions.models import Subscription

from .emails import send_promo_email

# Minimum gap between promo emails to the same free-tier user — weekly-ish,
# not "reach out to unpaid users" turning into daily nagging.
PROMO_MIN_INTERVAL_DAYS = 7


@shared_task
def send_promo_campaign_task():
    """Nudge free-tier (never-converted) users toward VIP. Skips anyone who
    unsubscribed (send_promo_email also checks this itself — belt and
    suspenders) and anyone reminded within PROMO_MIN_INTERVAL_DAYS."""
    now = timezone.now()
    cutoff = now - timedelta(days=PROMO_MIN_INTERVAL_DAYS)
    candidates = Subscription.objects.filter(
        plan='free', marketing_opt_out=False, user__is_staff=False,
    ).exclude(user__email='').filter(
        Q(last_promo_sent_at__isnull=True) | Q(last_promo_sent_at__lt=cutoff)
    ).select_related('user')

    sent = 0
    for sub in candidates:
        if send_promo_email(sub.user):
            sub.last_promo_sent_at = now
            sub.save(update_fields=['last_promo_sent_at'])
            sent += 1
    return {'sent': sent, 'candidates': candidates.count()}
