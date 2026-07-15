import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .access import is_vip_user
from .models import Subscription, PaymentRecord
from .payments import verify_and_activate
from .paystack import PaystackError, initialize_transaction

logger = logging.getLogger(__name__)

PAGE_SIZE = 20

PLANS = {
    'vip': {
        'name': 'VIP',
        'price_monthly': 10,
        'price_3month': 27,
        'price_6month': 50,
        'currency': 'USD',
        'features': [
            'All live signals (free + VIP)',
            'Telegram VIP channel access',
            'Full TP1, TP2, TP3 targets',
            'Trade analysis & reasoning',
            'Priority signal alerts',
            'Full signal history',
            'Dedicated support',
        ]
    },
    'free': {
        'name': 'Free',
        'price_monthly': 0,
        'features': [
            'Locked signal alerts on Telegram',
            'Win announcements after the fact',
            'Free Telegram channel access',
        ]
    }
}

def plans(request):
    return render(request, 'subscriptions/plans.html', {'plans': PLANS})

def _amount_for(plan_data, months):
    if months == 1:
        return plan_data['price_monthly'], 1
    if months == 3:
        return plan_data['price_3month'], 3
    return plan_data['price_6month'], 6

@login_required
def checkout(request, plan):
    if plan not in PLANS or plan == 'free':
        return redirect('plans')
    if not request.user.email:
        messages.error(request, 'Add an email to your profile before checking out — Paystack requires one for the receipt.')
        return redirect('profile')
    plan_data = PLANS[plan]

    if request.method == 'POST':
        months = int(request.POST.get('months', 1))
        method = request.POST.get('method')  # 'mpesa' or 'card'
        amount_usd, months = _amount_for(plan_data, months)

        if method == 'mpesa':
            currency = 'KES'
            amount = round(amount_usd * settings.USD_TO_KES_RATE, 2)
            channels = ['card', 'mobile_money']
        else:
            currency = 'USD'
            amount = amount_usd
            channels = ['card']

        payment = PaymentRecord.objects.create(
            user=request.user, amount=amount, currency=currency, plan=plan, months=months,
            gateway='paystack', status='pending',
            reference=f'fxp-{request.user.pk}-{plan}-{months}-{int(timezone.now().timestamp())}',
        )
        try:
            data = initialize_transaction(
                email=request.user.email,
                amount=amount,
                currency=currency,
                channels=channels,
                reference=payment.reference,
                callback_url=request.build_absolute_uri(reverse('paystack_callback')),
            )
        except PaystackError as exc:
            payment.status = 'failed'
            payment.save(update_fields=['status'])
            messages.error(request, f"Couldn't start payment: {exc}")
            return redirect('plans')

        return redirect(data['authorization_url'])

    months = int(request.GET.get('months', 1))
    amount_usd, months = _amount_for(plan_data, months)
    amount_kes = round(amount_usd * settings.USD_TO_KES_RATE, 2)
    return render(request, 'subscriptions/checkout.html', {
        'plan': plan, 'months': months, 'amount_usd': amount_usd, 'amount_kes': amount_kes,
    })

def paystack_callback(request):
    reference = request.GET.get('reference') or request.GET.get('trxref')
    if not reference:
        messages.error(request, 'Missing payment reference.')
        return redirect('plans')
    if verify_and_activate(reference):
        messages.success(request, "Payment confirmed — you're VIP now!")
    else:
        messages.info(request, "Payment received, confirming — this can take a minute. Refresh if it doesn't update.")
    return redirect('my_subscription' if request.user.is_authenticated else 'login')

@csrf_exempt
@require_POST
def paystack_webhook(request):
    """Real-time payment confirmation, once deployed with a public HTTPS URL
    configured in the Paystack dashboard (Settings → API Keys & Webhooks).
    Until then this endpoint exists but Paystack has nowhere to send events —
    verify_pending_payments_task (Celery, every 2 min) keeps working as the
    fallback either way, and verify_and_activate() is idempotent so it's safe
    for both paths to race on the same reference.

    Signature verification per Paystack's docs: HMAC-SHA512 of the raw
    request body, keyed with the secret key, compared against the
    X-Paystack-Signature header. Must run on the raw bytes before any JSON
    parsing — re-serializing and re-hashing the parsed body would not
    reliably reproduce the same bytes Paystack signed."""
    signature = request.headers.get('X-Paystack-Signature', '')
    body = request.body
    expected = hmac.new(settings.PAYSTACK_SECRET_KEY.encode(), body, hashlib.sha512).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        logger.warning('Paystack webhook: signature mismatch or missing, rejecting')
        return HttpResponse(status=401)

    try:
        event = json.loads(body)
    except ValueError:
        logger.warning('Paystack webhook: unparseable body')
        return HttpResponse(status=400)

    if event.get('event') == 'charge.success':
        reference = event.get('data', {}).get('reference')
        if reference:
            verify_and_activate(reference)
        else:
            logger.warning('Paystack webhook: charge.success with no reference: %s', event)

    # Always 200 once the signature checks out, even for event types we
    # don't act on — Paystack retries on non-2xx, which would just replay
    # events we're deliberately ignoring.
    return HttpResponse(status=200)

@login_required
def vip_invite(request):
    """Generates a fresh single-use VIP channel invite on click, rather than
    linking to a static channel URL — the VIP channel is private and gated
    behind payment (see telegram_bot.access.create_vip_invite_link)."""
    if not is_vip_user(request.user):
        messages.info(request, "That's VIP-only. Upgrade to get access.")
        return redirect('plans')
    from telegram_bot.access import create_vip_invite_link
    link = create_vip_invite_link()
    if not link:
        messages.error(request, "Couldn't generate an invite link right now — try again shortly.")
        return redirect('my_subscription')
    return redirect(link)

@login_required
def my_subscription(request):
    sub, _ = Subscription.objects.get_or_create(user=request.user)
    payments = PaymentRecord.objects.filter(user=request.user).order_by('-created_at')
    page_obj = Paginator(payments, PAGE_SIZE).get_page(request.GET.get('page'))
    referrals = request.user.referrals_made.select_related('referred_user').order_by('-created_at')
    return render(request, 'subscriptions/my_subscription.html', {
        'subscription': sub,
        'is_vip': is_vip_user(request.user),
        'payments': page_obj,
        'page_obj': page_obj,
        'plans': PLANS,
        'referral_link': f'{settings.SITE_URL}/register/?ref={sub.referral_code}',
        'referrals': referrals,
    })
