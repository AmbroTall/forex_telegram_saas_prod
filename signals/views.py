from django.contrib import messages
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import Signal, SourceTrader
from subscriptions.access import is_vip_user

@login_required
def signal_list(request):
    is_vip = is_vip_user(request.user)

    open_signals = Signal.objects.filter(status='open')
    if not is_vip:
        open_signals = open_signals.filter(tier='free')

    return render(request, 'signals/list.html', {
        'signals': open_signals,
        'is_vip': is_vip,
    })

@login_required
def signal_detail(request, pk):
    signal = get_object_or_404(Signal, pk=pk)
    is_vip = is_vip_user(request.user)
    if signal.tier == 'vip' and not is_vip:
        messages.info(request, "That signal is VIP-only. Upgrade to unlock it.")
        return redirect('plans')
    return render(request, 'signals/detail.html', {'signal': signal, 'is_vip': is_vip})

def signal_history(request):
    pair = request.GET.get('pair', '')
    result = request.GET.get('result', '')
    signals = Signal.objects.filter(status='closed')
    if pair:
        signals = signals.filter(pair__icontains=pair)
    if result:
        signals = signals.filter(result=result)
    return render(request, 'signals/history.html', {'signals': signals, 'pair': pair, 'result': result})
