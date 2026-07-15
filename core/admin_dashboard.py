from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import User
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone

from signals.models import Signal, SourceTrader
from subscriptions.models import PaymentRecord, Referral, Subscription
from telegram_bot.models import TelegramLog, TelegramUpdateOffset

from .models import ContactMessage
from .views import _live_pnl, _stats


def _telegram_channel_status(chat_id):
    token = settings.TELEGRAM_BOT_TOKEN
    if not token or not chat_id:
        return {'ok': False, 'members': None}
    try:
        resp = requests.get(
            f"https://api.telegram.org/bot{token}/getChatMemberCount",
            params={'chat_id': chat_id}, timeout=10,
        )
        data = resp.json()
        if data.get('ok'):
            return {'ok': True, 'members': data['result']}
    except requests.RequestException:
        pass
    return {'ok': False, 'members': None}


@staff_member_required
def admin_overview(request):
    now = timezone.now()
    week_ago = now - timedelta(days=7)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    # Subscribers
    total_users = User.objects.count()
    vip_count = Subscription.objects.filter(plan='vip', is_active=True).exclude(expires_at__lt=now).count()
    free_count = total_users - vip_count

    # Recent activity
    recent_signups = User.objects.order_by('-date_joined')[:5]
    recent_payments = PaymentRecord.objects.filter(status='confirmed').order_by('-confirmed_at')[:5]

    # Signals per day, last 7 days
    signals_last_7d = (
        Signal.objects.filter(opened_at__gte=week_ago)
        .annotate(day=TruncDate('opened_at'))
        .values('day').annotate(count=Count('id')).order_by('day')
    )
    signals_today = Signal.objects.filter(opened_at__gte=today_start).count()

    # Telegram / bot status
    telegram_offset = TelegramUpdateOffset.objects.filter(pk=1).first()
    recent_logs = TelegramLog.objects.order_by('-sent_at')[:20]
    recent_log_success_rate = None
    if recent_logs:
        successes = sum(1 for l in recent_logs if l.success)
        recent_log_success_rate = round(successes / len(recent_logs) * 100, 1)
    free_channel_status = _telegram_channel_status(settings.TELEGRAM_FREE_CHANNEL)
    vip_channel_status = _telegram_channel_status(settings.TELEGRAM_VIP_CHANNEL)

    # Contact messages
    unread_messages = ContactMessage.objects.filter(is_read=False).order_by('-created_at')
    recent_messages = ContactMessage.objects.order_by('-created_at')[:5]

    # Referrals awaiting payout
    pending_referrals = Referral.objects.filter(status='eligible').select_related('referrer', 'referred_user')
    pending_referral_total = pending_referrals.aggregate(total=Sum('reward_amount_kes'))['total'] or 0

    context = {
        'total_users': total_users,
        'vip_count': vip_count,
        'free_count': free_count,
        'stats': _stats(),
        'live_pnl': _live_pnl(),
        'recent_signups': recent_signups,
        'recent_payments': recent_payments,
        'signals_today': signals_today,
        'signals_last_7d': list(signals_last_7d),
        'telegram_offset': telegram_offset,
        'recent_log_success_rate': recent_log_success_rate,
        'free_channel_status': free_channel_status,
        'vip_channel_status': vip_channel_status,
        'unread_messages': unread_messages,
        'unread_count': unread_messages.count(),
        'recent_messages': recent_messages,
        'pending_referrals': pending_referrals,
        'pending_referral_total': pending_referral_total,
        'traders_tracked': SourceTrader.objects.count(),
    }
    return render(request, 'core/admin_overview.html', context)
