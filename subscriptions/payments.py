import logging
from datetime import timedelta

import requests
from django.conf import settings
from django.utils import timezone

from .models import PaymentRecord, Referral, Subscription
from .paystack import PaystackError, verify_transaction

logger = logging.getLogger(__name__)


def _notify_telegram(chat_id, text):
    token = settings.TELEGRAM_BOT_TOKEN
    if not token or not chat_id:
        return False
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={'chat_id': chat_id, 'text': text, 'parse_mode': 'Markdown'},
        timeout=15,
    )
    return resp.status_code == 200


def verify_and_activate(reference):
    """Single source of truth for turning a Paystack reference into an active
    VIP subscription. Called from the website's post-payment redirect, the
    Celery poller (subscriptions.tasks), and — indirectly, once the payer
    checks out — the Telegram registration flow. Idempotent: only acts on
    payments still 'pending', so it's safe to call repeatedly."""
    try:
        payment = PaymentRecord.objects.get(reference=reference, status='pending')
    except PaymentRecord.DoesNotExist:
        return False

    try:
        data = verify_transaction(reference)
    except PaystackError as exc:
        logger.error('Paystack verify failed for %s: %s', reference, exc)
        return False

    if data.get('status') != 'success':
        if data.get('status') in ('failed', 'abandoned'):
            payment.status = 'failed'
            payment.save(update_fields=['status'])
        return False

    payment.status = 'confirmed'
    payment.confirmed_at = timezone.now()
    payment.save(update_fields=['status', 'confirmed_at'])

    sub, _ = Subscription.objects.get_or_create(user=payment.user)
    sub.plan = 'vip'
    sub.is_active = True
    sub.expires_at = timezone.now() + timedelta(days=30 * payment.months)
    sub.save(update_fields=['plan', 'is_active', 'expires_at'])

    from telegram_bot.access import create_vip_invite_link
    invite_link = create_vip_invite_link()

    if payment.telegram_chat_id:
        note = f"\n\n🔓 Your VIP channel invite (single-use): {invite_link}" if invite_link else ""
        _notify_telegram(
            payment.telegram_chat_id,
            f"✅ Payment confirmed — you're VIP now! Access lasts until "
            f"{sub.expires_at:%Y-%m-%d}.{note}",
        )

    from core.emails import send_receipt_email
    send_receipt_email(payment, invite_link=invite_link)

    # First VIP payment only — a referral reward is earned once, not on
    # every renewal. Only fires if this user was actually referred AND
    # hasn't already triggered a reward (status='pending' guards both).
    referral = Referral.objects.filter(referred_user=payment.user, status='pending').first()
    if referral:
        referral.status = 'eligible'
        referral.triggering_payment = payment
        referral.eligible_at = timezone.now()
        referral.save(update_fields=['status', 'triggering_payment', 'eligible_at'])
        from core.emails import send_referral_reward_email
        send_referral_reward_email(referral)

    return True
