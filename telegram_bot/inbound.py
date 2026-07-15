import logging
import re
import time

import requests
from django.conf import settings
from django.contrib.auth.models import User

from .models import TelegramUpdateOffset

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
VIP_MONTHLY_USD = 10


def _api(method, **params):
    token = settings.TELEGRAM_BOT_TOKEN
    resp = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=params, timeout=15)
    return resp.json()


def _reply(chat_id, text):
    _api('sendMessage', chat_id=chat_id, text=text, parse_mode='Markdown')


def _get_or_create_user(email):
    user = User.objects.filter(email__iexact=email).first()
    if user:
        return user, False
    base_username = re.sub(r'[^a-zA-Z0-9_]', '', email.split('@')[0]) or 'vipuser'
    username = base_username
    suffix = 1
    while User.objects.filter(username=username).exists():
        suffix += 1
        username = f'{base_username}{suffix}'
    user = User.objects.create(username=username, email=email)
    # No password — this account only exists because the person messaged the
    # bot, never typed a password anywhere. If they want website login too,
    # send_set_password_email gives them a secure link to set one themselves;
    # we never generate or email an actual password (see conversation notes).
    user.set_unusable_password()
    user.save()
    return user, True


def _active_vip_subscription(user):
    from django.utils import timezone
    from subscriptions.models import Subscription
    return Subscription.objects.filter(user=user, plan='vip', is_active=True).exclude(
        expires_at__lt=timezone.now()).first()


def _start_vip_checkout(chat_id, email):
    from subscriptions.models import PaymentRecord
    from subscriptions.paystack import PaystackError, initialize_transaction

    if not _EMAIL_RE.match(email):
        _reply(chat_id, "That doesn't look like a valid email. Try: `/vip you@example.com`")
        return

    user, created = _get_or_create_user(email)

    # Already paid — hand out a fresh invite instead of charging again. Also
    # covers website purchasers coming to Telegram to claim their invite.
    if _active_vip_subscription(user):
        from telegram_bot.access import create_vip_invite_link
        link = create_vip_invite_link()
        if link:
            _reply(chat_id, f"✅ You're already VIP. Here's your invite (single-use): {link}")
        else:
            _reply(chat_id, "You're already VIP, but I couldn't generate an invite link just now — try again shortly.")
        return

    if created:
        from core.emails import send_set_password_email
        send_set_password_email(user)

    reference = f'fxp-tg-{user.pk}-{int(time.time())}'
    payment = PaymentRecord.objects.create(
        user=user, amount=VIP_MONTHLY_USD, currency='USD', plan='vip', months=1,
        gateway='paystack', status='pending', reference=reference,
        telegram_chat_id=str(chat_id),
    )
    try:
        data = initialize_transaction(email=email, amount_usd=VIP_MONTHLY_USD, reference=reference)
    except PaystackError as exc:
        payment.status = 'failed'
        payment.save(update_fields=['status'])
        _reply(chat_id, f"Couldn't start payment right now ({exc}). Please try again shortly.")
        return

    note = f"New account created — check {email} for a link to set a website password if you want one.\n\n" if created else ""
    _reply(
        chat_id,
        f"{note}💳 VIP is ${VIP_MONTHLY_USD}/month.\nPay here: {data['authorization_url']}\n\n"
        f"Once payment goes through we'll confirm automatically and message you here — usually within a couple of minutes.",
    )


def _handle_message(message):
    chat_id = message.get('chat', {}).get('id')
    text = (message.get('text') or '').strip()
    if not chat_id or not text:
        return

    if text.startswith('/start') or text == '/vip':
        _reply(
            chat_id,
            "👋 Welcome to FX Pulse.\n\nTo subscribe to VIP ($10/month — full signals with TP1/TP2/TP3), "
            "send:\n`/vip your@email.com`\n\nOr subscribe on the website instead: "
            f"{settings.SITE_URL}/subscriptions/plans/",
        )
        return

    if text.startswith('/vip '):
        email = text[len('/vip '):].strip()
        _start_vip_checkout(chat_id, email)
        return


def poll_updates(limit=50):
    """Fetch and process new Telegram updates since the last processed
    update_id. Polling rather than a webhook because the site has no public
    HTTPS endpoint yet (still localhost) — see subscriptions.tasks for the
    same constraint on payment confirmation."""
    if not settings.TELEGRAM_BOT_TOKEN:
        return {'processed': 0}

    offset_row, _ = TelegramUpdateOffset.objects.get_or_create(pk=1)
    params = {'timeout': 0, 'limit': limit}
    if offset_row.last_update_id:
        params['offset'] = offset_row.last_update_id + 1

    result = _api('getUpdates', **params)
    if not result.get('ok'):
        logger.error('Telegram getUpdates failed: %s', result)
        return {'processed': 0, 'error': result.get('description')}

    updates = result.get('result', [])
    processed = 0
    max_update_id = offset_row.last_update_id
    for update in updates:
        max_update_id = max(max_update_id, update['update_id'])
        message = update.get('message') or update.get('channel_post')
        if message:
            try:
                _handle_message(message)
                processed += 1
            except Exception:
                logger.exception('Failed processing Telegram update %s', update.get('update_id'))

    if max_update_id != offset_row.last_update_id:
        offset_row.last_update_id = max_update_id
        offset_row.save(update_fields=['last_update_id'])

    return {'processed': processed, 'fetched': len(updates)}
