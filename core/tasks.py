from celery import shared_task
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta

from subscriptions.models import Subscription

from .emails import send_promo_email

# Win-back/FOMO drip for anyone sitting on the free plan — either never
# converted, or a lapsed VIP just downgraded back to free (see
# subscriptions.tasks.send_renewal_reminders_task, which resets
# promo_sequence_count/promo_sequence_started_at on that downgrade so the
# sequence below restarts for them same as a fresh signup). Up to
# PROMO_BURST_COUNT emails a few days apart right after
# promo_sequence_started_at, then settles into a standing monthly nudge.
PROMO_BURST_COUNT = 3
PROMO_BURST_INTERVAL_DAYS = 3
PROMO_MONTHLY_INTERVAL_DAYS = 30


@shared_task
def send_promo_campaign_task():
    """Nudge free-tier (never-converted or lapsed) users toward VIP. Skips
    anyone who unsubscribed (send_promo_email also checks this itself — belt
    and suspenders) and anyone not yet due for their next send in the
    burst-then-monthly cadence described above. Runs daily (see
    CELERY_BEAT_SCHEDULE) so the burst spacing can actually land within the
    first week; most days it will simply find nobody due."""
    now = timezone.now()
    burst_cutoff = now - timedelta(days=PROMO_BURST_INTERVAL_DAYS)
    monthly_cutoff = now - timedelta(days=PROMO_MONTHLY_INTERVAL_DAYS)
    candidates = Subscription.objects.filter(
        plan='free', marketing_opt_out=False, user__is_staff=False,
    ).exclude(user__email='').filter(
        Q(last_promo_sent_at__isnull=True)
        | (Q(promo_sequence_count__lt=PROMO_BURST_COUNT) & Q(last_promo_sent_at__lt=burst_cutoff))
        | (Q(promo_sequence_count__gte=PROMO_BURST_COUNT) & Q(last_promo_sent_at__lt=monthly_cutoff))
    ).select_related('user')

    sent = 0
    for sub in candidates:
        if send_promo_email(sub.user):
            if sub.promo_sequence_started_at is None:
                sub.promo_sequence_started_at = now
            sub.last_promo_sent_at = now
            sub.promo_sequence_count += 1
            sub.save(update_fields=['last_promo_sent_at', 'promo_sequence_count', 'promo_sequence_started_at'])
            sent += 1
    return {'sent': sent, 'candidates': candidates.count()}
