from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import Subscription, PaymentRecord
from django.utils import timezone
from datetime import timedelta

PLANS = {
    'vip': {
        'name': 'VIP',
        'price_monthly': 1000,
        'price_3month': 2700,
        'price_6month': 5000,
        'currency': 'KES',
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
            '2 free signals per day',
            'Telegram free channel',
            'TP1 only',
            'Basic history access',
        ]
    }
}

def plans(request):
    return render(request, 'subscriptions/plans.html', {'plans': PLANS})

@login_required
def checkout(request, plan):
    if plan not in PLANS or plan == 'free':
        return redirect('plans')
    plan_data = PLANS[plan]
    months = int(request.GET.get('months', 1))
    if months == 1:
        amount = plan_data['price_monthly']
    elif months == 3:
        amount = plan_data['price_3month']
    else:
        amount = plan_data['price_6month']
        months = 6

    if request.method == 'POST':
        mpesa_code = request.POST.get('mpesa_code', '').strip()
        telegram_username = request.POST.get('telegram_username', '').strip()
        payment = PaymentRecord.objects.create(
            user=request.user,
            amount=amount,
            plan=plan,
            months=months,
            mpesa_code=mpesa_code,
            status='pending',
        )
        if telegram_username:
            sub, _ = Subscription.objects.get_or_create(user=request.user)
            sub.telegram_username = telegram_username
            sub.save()
        messages.success(request, f"Payment submitted! Your M-Pesa code {mpesa_code} is being verified. Access granted within 1 hour.")
        return redirect('my_subscription')

    return render(request, 'subscriptions/checkout.html', {
        'plan': plan,
        'plan_data': plan_data,
        'amount': amount,
        'months': months,
        'paybill': '400222',
        'account': request.user.username.upper(),
    })

@login_required
def confirm_payment(request):
    return redirect('my_subscription')

@login_required
def my_subscription(request):
    try:
        sub = Subscription.objects.get(user=request.user)
    except Subscription.DoesNotExist:
        sub = None
    payments = PaymentRecord.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'subscriptions/my_subscription.html', {
        'subscription': sub,
        'payments': payments,
        'plans': PLANS,
    })
