from celery import shared_task
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta

from .models import PaymentRecord, Subscription
from .payments import verify_and_activate

# How soon before expiry to start warning, and the minimum gap between
# repeat "expiring soon" reminders so a 3-day-daily task doesn't nag daily.
REMIND_WITHIN_DAYS = 3
REMIND_MIN_GAP_DAYS = 2


@shared_task
def verify_pending_payments_task():
    """Poll every pending Paystack payment and activate VIP on success.

    This exists because the site has no public HTTPS endpoint yet (still on
    localhost — see production-readiness notes), so Paystack's webhook can't
    reach us and the browser callback redirect isn't a reliable-enough source
    of truth on its own (a closed tab means it never fires). Polling is the
    one confirmation path that works regardless of deployment status. Once a
    real domain exists, add a signed webhook receiver for near-instant
    confirmation and keep this as the fallback.
    """
    pending = PaymentRecord.objects.filter(status='pending', gateway='paystack')
    confirmed = 0
    for payment in pending:
        if verify_and_activate(payment.reference):
            confirmed += 1
    return {'checked': pending.count(), 'confirmed': confirmed}


@shared_task
def send_renewal_reminders_task():
    """Daily: warn VIP subs approaching expiry, and notify+downgrade ones
    that already passed it. activate_vip/verify_and_activate never flip
    plan/is_active back on their own on expiry (is_vip_user() checks
    expires_at itself for access control) — this task is what actually
    reconciles the DB plan field and tells the user, once per expiry event."""
    from core.emails import send_renewal_reminder_email
    now = timezone.now()

    overdue = Subscription.objects.filter(plan='vip', expires_at__lt=now)
    overdue_sent = 0
    for sub in overdue:
        if sub.last_renewal_reminder_sent_at and sub.last_renewal_reminder_sent_at >= sub.expires_at:
            continue  # already handled this expiry event
        send_renewal_reminder_email(sub, overdue=True)
        sub.plan = 'free'
        sub.last_renewal_reminder_sent_at = now
        # Restart the win-back drip (core.tasks.send_promo_campaign_task) from
        # scratch now that they're back on free — same burst-then-monthly
        # sequence a brand new signup gets, not "already used up" from
        # whatever they got while they were still VIP.
        sub.promo_sequence_count = 0
        sub.promo_sequence_started_at = now
        sub.save(update_fields=['plan', 'last_renewal_reminder_sent_at', 'promo_sequence_count', 'promo_sequence_started_at'])
        overdue_sent += 1

    soon_cutoff = now + timedelta(days=REMIND_WITHIN_DAYS)
    recently_reminded = now - timedelta(days=REMIND_MIN_GAP_DAYS)
    expiring_soon = Subscription.objects.filter(
        plan='vip', is_active=True, expires_at__gte=now, expires_at__lte=soon_cutoff,
    ).filter(Q(last_renewal_reminder_sent_at__isnull=True) | Q(last_renewal_reminder_sent_at__lt=recently_reminded))
    soon_sent = 0
    for sub in expiring_soon:
        send_renewal_reminder_email(sub, overdue=False)
        sub.last_renewal_reminder_sent_at = now
        sub.save(update_fields=['last_renewal_reminder_sent_at'])
        soon_sent += 1

    return {'overdue_sent': overdue_sent, 'expiring_soon_sent': soon_sent}
