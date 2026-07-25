from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.paginator import Paginator
from django.shortcuts import render, redirect
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.utils.http import urlsafe_base64_decode
from signals.models import Signal, SourceTrader
from subscriptions.access import is_vip_user
from subscriptions.models import Subscription
from django.db.models import Sum
from django.utils import timezone

PAGE_SIZE = 20

from .emails import send_contact_autoreply, send_contact_notification, send_welcome_email
from .forms import ContactForm, ProfileForm, RegisterForm
from .models import ContactMessage
from .tokens import email_verification_token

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

def _live_pnl():
    """Aggregate unrealized P&L across currently open signals, refreshed
    every sync cycle (signals.aggregation.sync._update_floating_pnl) — real
    tracked numbers, not simulated for display."""
    open_with_data = Signal.objects.filter(status='open', floating_pnl__isnull=False)
    totals = open_with_data.aggregate(pnl=Sum('floating_pnl'), pips=Sum('floating_pips'))
    return {
        'pnl': totals['pnl'] or 0,
        'pips': totals['pips'] or 0,
        'count': open_with_data.count(),
    }


def _traders_ranked_by_real_performance(traders_qs):
    """SourceTrader.win_rate/total_pips/total_signals are stale/unset for
    ZuluTrade traders (only the Myfxbook sync path ever writes them) — compute
    real performance from closed Signal rows instead, so the leaderboard and
    landing page reflect actual trade outcomes rather than default zeros."""
    traders = list(traders_qs)
    for t in traders:
        closed = Signal.objects.filter(source_trader=t, status='closed')
        total = closed.count()
        wins = closed.filter(result='win').count()
        t.computed_win_rate = round(wins / total * 100, 1) if total else 0
        t.computed_total_pips = closed.filter(result='win').aggregate(Sum('pips_gained'))['pips_gained__sum'] or 0
        t.computed_total_signals = total
    traders.sort(key=lambda t: t.computed_win_rate, reverse=True)
    return traders


def landing(request):
    top_signals = Signal.objects.filter(status='closed', result='win').order_by('-closed_at')[:6]
    top_traders = _traders_ranked_by_real_performance(SourceTrader.objects.all())[:5]
    hero_signal = Signal.objects.filter(status='open', tier='free').order_by('-opened_at').first()
    return render(request, 'core/landing.html', {
        'top_signals': top_signals, 'top_traders': top_traders,
        'hero_signal': hero_signal, 'stats': _stats(), 'live_pnl': _live_pnl(),
        'is_vip': is_vip_user(request.user)})

@login_required
def dashboard(request):
    sub, _ = Subscription.objects.get_or_create(user=request.user)
    is_vip = is_vip_user(request.user)
    live_signals = Signal.objects.filter(status='open')
    if not is_vip:
        live_signals = live_signals.filter(tier='free')[:2]
    else:
        # Was unsliced for VIP users — an ever-growing dashboard widget as
        # more signals stay open. This is a small "live now" preview, not the
        # full paginated list (that's /signals/), so cap it like recent_signals.
        live_signals = live_signals[:10]
    recent_signals = Signal.objects.filter(status='closed').order_by('-closed_at')[:10]
    return render(request, 'core/dashboard.html', {
        'subscription': sub, 'is_vip': is_vip,
        'live_signals': live_signals, 'recent_signals': recent_signals,
        'stats': _stats(), 'live_pnl': _live_pnl(),
        'referral_link': f'{settings.SITE_URL}/register/?ref={sub.referral_code}'})

def leaderboard(request):
    traders = _traders_ranked_by_real_performance(SourceTrader.objects.all())
    page_obj = Paginator(traders, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'core/leaderboard.html', {'traders': page_obj, 'page_obj': page_obj})

def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    next_url = request.GET.get('next') or 'dashboard'
    ref_code = request.GET.get('ref') or request.POST.get('ref', '')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            Subscription.objects.update_or_create(
                user=user, defaults={
                    'phone_number': form.cleaned_data['phone_number'],
                    'agreed_to_terms_at': timezone.now(),
                })
            if ref_code:
                from subscriptions.models import Referral, Subscription as Sub
                referrer_sub = Sub.objects.filter(referral_code=ref_code).exclude(user=user).first()
                if referrer_sub:
                    Referral.objects.create(referrer=referrer_sub.user, referred_user=user, code_used=ref_code)
            send_welcome_email(request, user)
            login(request, user)
            return redirect(next_url)
    else:
        form = RegisterForm()
    return render(request, 'registration/register.html', {'form': form, 'next': next_url, 'ref_code': ref_code})

def verify_email(request, uidb64, token):
    try:
        uid = urlsafe_base64_decode(uidb64).decode()
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is not None and email_verification_token.check_token(user, token):
        sub, _ = Subscription.objects.get_or_create(user=user)
        sub.email_verified = True
        sub.save(update_fields=['email_verified'])
        messages.success(request, 'Email confirmed — thanks!')
    else:
        messages.error(request, 'That verification link is invalid or has expired.')
    return redirect('dashboard' if request.user.is_authenticated else 'login')

def unsubscribe(request, uidb64, token):
    """One-click unsubscribe target (RFC 8058) — also reachable by clicking
    the link in a promo email. Only ever flips marketing_opt_out; never
    touches account status or transactional mail eligibility. Uses GET
    (idempotent) rather than requiring a POST, since mail clients' one-click
    unsubscribe support fires a plain request, not a form submission — see
    core.emails._send's List-Unsubscribe-Post header."""
    try:
        uid = urlsafe_base64_decode(uidb64).decode()
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    valid = user is not None and default_token_generator.check_token(user, token)
    if valid:
        sub, _ = Subscription.objects.get_or_create(user=user)
        sub.marketing_opt_out = True
        sub.save(update_fields=['marketing_opt_out'])
    return render(request, 'core/unsubscribed.html', {'valid': valid})

@login_required
def resend_verification(request):
    send_welcome_email(request, request.user)
    messages.success(request, 'Verification email sent — check your inbox.')
    return redirect('profile')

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

def contact(request):
    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            name = form.cleaned_data['name']
            email = form.cleaned_data['email']
            message = form.cleaned_data['message']
            ContactMessage.objects.create(name=name, email=email, message=message)
            send_contact_notification(name, email, message)
            send_contact_autoreply(name, email, message)
            messages.success(request, "Message sent — we'll get back to you soon.")
            return redirect('contact')
    else:
        form = ContactForm()
    return render(request, 'core/contact.html', {'form': form})

LEGAL_LAST_UPDATED = 'July 25, 2026'

def terms(request):
    return render(request, 'core/terms.html', {
        'last_updated': LEGAL_LAST_UPDATED,
        'support_email': settings.SUPPORT_EMAIL,
    })

def privacy(request):
    return render(request, 'core/privacy.html', {
        'last_updated': LEGAL_LAST_UPDATED,
        'support_email': settings.SUPPORT_EMAIL,
    })
