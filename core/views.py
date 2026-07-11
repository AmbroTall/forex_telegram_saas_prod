from django.contrib import messages
from django.contrib.auth.models import User
from django.shortcuts import render, redirect
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from signals.models import Signal, SourceTrader
from subscriptions.access import get_subscription, is_vip_user
from subscriptions.models import Subscription
from django.db.models import Sum
from django.utils import timezone

from .forms import ProfileForm, RegisterForm

def _stats():
    closed = Signal.objects.filter(status='closed')
    total = closed.count()
    wins = closed.filter(result='win').count()
    win_rate = round((wins / total) * 100, 1) if total else 0
    total_pips = closed.filter(result='win').aggregate(Sum('pips_gained'))['pips_gained__sum'] or 0
    month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_pips = closed.filter(result='win', closed_at__gte=month_start).aggregate(Sum('pips_gained'))['pips_gained__sum'] or 0
    return {'total_signals': total, 'win_rate': win_rate, 'total_pips': total_pips,
            'monthly_pips': monthly_pips, 'traders_tracked': SourceTrader.objects.count(),
            'total_users': User.objects.count()}

def landing(request):
    top_signals = Signal.objects.filter(status='closed', result='win').order_by('-closed_at')[:6]
    top_traders = SourceTrader.objects.order_by('-win_rate')[:5]
    hero_signal = Signal.objects.filter(status='open', tier='free').order_by('-opened_at').first()
    return render(request, 'core/landing.html', {
        'top_signals': top_signals, 'top_traders': top_traders,
        'hero_signal': hero_signal, 'stats': _stats()})

@login_required
def dashboard(request):
    sub = get_subscription(request.user)
    is_vip = is_vip_user(request.user)
    live_signals = Signal.objects.filter(status='open')
    if not is_vip:
        live_signals = live_signals.filter(tier='free')[:2]
    recent_signals = Signal.objects.filter(status='closed').order_by('-closed_at')[:10]
    return render(request, 'core/dashboard.html', {
        'subscription': sub, 'is_vip': is_vip,
        'live_signals': live_signals, 'recent_signals': recent_signals, 'stats': _stats()})

def leaderboard(request):
    traders = SourceTrader.objects.order_by('-win_rate')
    return render(request, 'core/leaderboard.html', {'traders': traders})

def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    next_url = request.GET.get('next') or 'dashboard'
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            Subscription.objects.update_or_create(
                user=user, defaults={'phone_number': form.cleaned_data['phone_number']})
            login(request, user)
            return redirect(next_url)
    else:
        form = RegisterForm()
    return render(request, 'registration/register.html', {'form': form, 'next': next_url})

@login_required
def profile(request):
    sub, _ = Subscription.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=request.user, subscription=sub)
        if form.is_valid():
            form.save()
            sub.phone_number = form.cleaned_data['phone_number']
            sub.telegram_username = form.cleaned_data['telegram_username']
            sub.mpesa_number = form.cleaned_data['mpesa_number']
            sub.save(update_fields=['phone_number', 'telegram_username', 'mpesa_number'])
            messages.success(request, 'Profile updated.')
            return redirect('profile')
    else:
        form = ProfileForm(instance=request.user, subscription=sub)
    return render(request, 'core/profile.html', {'form': form, 'subscription': sub, 'is_vip': is_vip_user(request.user)})
