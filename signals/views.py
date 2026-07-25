from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import Signal, SourceTrader
from subscriptions.access import is_vip_user
from core.views import show_live_badge

PAGE_SIZE = 20

@login_required
def signal_list(request):
    is_vip = is_vip_user(request.user)

    open_signals = Signal.objects.filter(status='open')
    if not is_vip:
        open_signals = open_signals.filter(tier='free')

    page_obj = Paginator(open_signals, PAGE_SIZE).get_page(request.GET.get('page'))

    return render(request, 'signals/list.html', {
        'signals': page_obj,
        'page_obj': page_obj,
        'is_vip': is_vip,
        'show_live': show_live_badge(request.user),
    })

@login_required
def signal_detail(request, pk):
    signal = get_object_or_404(Signal, pk=pk)
    is_vip = is_vip_user(request.user)
    if signal.tier == 'vip' and not is_vip:
        messages.info(request, "That signal is VIP-only. Upgrade to unlock it.")
        return redirect('plans')
    return render(request, 'signals/detail.html', {
        'signal': signal, 'is_vip': is_vip, 'show_live': show_live_badge(request.user),
    })

def signal_history(request):
    pair = request.GET.get('pair', '')
    result = request.GET.get('result', '')
    signals = Signal.objects.filter(status='closed')
    if pair:
        signals = signals.filter(pair__icontains=pair)
    if result:
        signals = signals.filter(result=result)
    page_obj = Paginator(signals, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'signals/history.html', {
        'signals': page_obj, 'page_obj': page_obj, 'pair': pair, 'result': result,
        'is_vip': is_vip_user(request.user),
    })
