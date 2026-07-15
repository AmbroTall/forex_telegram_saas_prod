import logging

import requests
from django.conf import settings

from .bot import _sanitize
from .models import TelegramLog

logger = logging.getLogger(__name__)

# Rotated in order (not randomly) via TelegramLog's own send count, so the
# same message never repeats back-to-back and every template gets equal
# airtime over time. All numeric placeholders are pulled from real, live
# stats (core.views._stats) — never fabricated — so the FOMO is real.
FOMO_TEMPLATES = [
    "🔒 While you were reading this, VIP members got another signal with full TP2/TP3 levels. Free tier sees the headline — VIP sees the whole trade.\n{vip_link}",
    "📊 Tracked win rate right now: {win_rate}%. VIP subscribers get every signal behind that number — free tier only sees a filtered slice.\nUpgrade → {vip_link}",
    "⏳ Signals move fast. By the time a free-tier signal reaches you, VIP members have already had it — with tighter entries and full TP levels.\nDon't lag behind. {vip_link}",
    "💡 {total_pips}+ pips tracked and counting. The full breakdown — every trader, every pair, every level — lives in VIP.\n{vip_link}",
    "🚪 Free tier is the preview. VIP is the full signal desk: more pairs, more traders, deeper levels.\nStep in → {vip_link}",
    "📈 {win_rate}% tracked win rate. The signals behind it are sitting in VIP right now.\n{vip_link}",
    "🎯 VIP members trade with TP1, TP2 *and* TP3 on every signal. Free tier gets TP1.\nClose the gap → {vip_link}",
    "🔔 Missed a signal today? VIP members didn't — every trade lands there first, free tier gets the highlights after.\n{vip_link}",
    "🧠 Free shows you that we called it. VIP shows you how — full levels, every trader, real time.\n{vip_link}",
    "⚡ The traders behind {total_signals}+ tracked signals are posting in VIP right now. Free tier sees the wins after the fact.\nSee it live → {vip_link}",
]

WIN_AMPLIFY_TEMPLATES = [
    "{emoji} WIN: #{pair} {direction}\nEntry: {entry} | SL: {sl} | TP1: {tp1}\nClosed +{pips} pips — this is exactly what you missed by not being in VIP.\nNext one's already loading → {vip_link}",
    "{emoji} Called and closed: #{pair} {direction} (Entry {entry} → +{pips} pips)\nSL: {sl} | TP1: {tp1}\nVIP subscribers had this signal — with TP2/TP3 — while it was still live. You saw the padlock. This is what was behind it.\n{vip_link}",
    "{emoji} #{pair} {direction} — Entry {entry}, SL {sl}, TP1 {tp1}. +{pips} pips banked.\nFree tier sees it after the close. VIP saw it at entry.\n{vip_link}",
    "{emoji} Another one closes green: #{pair} {direction} (Entry {entry} | SL {sl} | TP1 {tp1}) +{pips} pips.\nThe next signal is already loading in VIP.\nDon't watch from the sidelines → {vip_link}",
]

# Tick/fire are reserved for genuinely big wins so they stay meaningful
# rather than appearing on every close — 20 pips is roughly double the
# median win size observed so far (3-11 pips), easy to retune.
BIG_WIN_PIPS = 20
BIG_WIN_EMOJIS = ['✅', '🔥']
REGULAR_WIN_EMOJIS = ['🎯', '📈']

# Pair and direction are deliberately NOT shown here — either one alone is
# enough for a free-tier reader to go place the trade themselves without
# paying. Every field is masked; only the VIP channel has real data.
TEASER_TEMPLATES = [
    "🔔 NEW SIGNAL — FULLY LOCKED 🔒\nPair: 🔒🔒🔒/🔒🔒🔒 · Direction: 🔒🔒🔒🔒\nEntry 🔒 · SL 🔒 · TP1-3 🔒\nIt's already live in VIP. Unlock it → {vip_link}",
    "📡 Incoming signal detected...\nPair 🔒🔒🔒/🔒🔒🔒 · Direction 🔒🔒🔒🔒 · Entry 🔒 · SL 🔒 · TP 🔒\nVIP members already know what this is.\n{vip_link}",
    "🚨 A signal just triggered. Not telling you the pair, the direction, or the levels — that's what VIP is for.\n🔒🔒🔒 🔒🔒🔒 🔒🔒🔒 🔒🔒🔒\nUnlock everything → {vip_link}",
    "⚡ Signal #🔒🔒🔒🔒🔒 is live in VIP right now — pair, direction, entry, SL, TP, all of it.\nFree tier gets this message. VIP gets the trade.\n{vip_link}",
]


def _vip_link():
    return f"{settings.SITE_URL}/subscriptions/plans/"


def _site_link():
    return settings.SITE_URL


def _send(text, purpose, signal_pair=''):
    token = settings.TELEGRAM_BOT_TOKEN
    channel = settings.TELEGRAM_FREE_CHANNEL
    if not token or not channel:
        return False

    text = f"{text}\n\n🌐 {_site_link()}"
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={'chat_id': channel, 'text': text, 'parse_mode': 'Markdown'},
    )
    success = resp.status_code == 200
    if not success:
        logger.error('Telegram marketing send failed (%s) purpose=%s: %s',
                     resp.status_code, purpose, resp.text[:300])
    TelegramLog.objects.create(
        signal_pair=signal_pair, message=text, channel=str(channel),
        purpose=purpose, success=success)
    return success


def send_fomo_message():
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_FREE_CHANNEL:
        return False
    from core.views import _stats  # local import: avoids a core<->telegram_bot import cycle
    stats = _stats()
    count = TelegramLog.objects.filter(purpose='fomo').count()
    template = FOMO_TEMPLATES[count % len(FOMO_TEMPLATES)]
    text = template.format(
        vip_link=_vip_link(),
        win_rate=stats['win_rate'],
        total_pips=stats['total_pips'],
        total_signals=stats['total_signals'],
    )
    return _send(text, purpose='fomo')


def send_win_amplification(signal):
    """Post a real win to the public channel with a VIP CTA. Idempotent —
    safe to call every time a sync sees this signal, only sends once."""
    if signal.public_win_posted:
        return False
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_FREE_CHANNEL:
        return False
    count = TelegramLog.objects.filter(purpose='win_amplify').count()
    template = WIN_AMPLIFY_TEMPLATES[count % len(WIN_AMPLIFY_TEMPLATES)]
    pips = abs(signal.pips_gained)
    emoji_pool = BIG_WIN_EMOJIS if pips >= BIG_WIN_PIPS else REGULAR_WIN_EMOJIS
    text = template.format(
        emoji=emoji_pool[count % len(emoji_pool)],
        pair=_sanitize(signal.pair),
        direction=signal.direction.upper(),
        pips=pips,
        entry=signal.entry_price if signal.entry_price is not None else 'N/A',
        sl=signal.stop_loss if signal.stop_loss is not None else 'N/A',
        tp1=signal.take_profit_1 if signal.take_profit_1 is not None else 'N/A',
        vip_link=_vip_link(),
    )
    if signal.sl_tp_estimated:
        text += "\n_(FX Pulse levels)_"
    sent = _send(text, purpose='win_amplify', signal_pair=signal.pair)
    if sent:
        signal.public_win_posted = True
        signal.save(update_fields=['public_win_posted'])
    return sent


def send_signal_teaser(signal):
    """Post a fully-locked teaser for a brand-new signal to the public
    channel — pair and direction masked too, not just entry/SL/TP, since
    either alone is enough to trade on without paying. CTA to VIP where the
    real signal is already posted. Idempotent like send_win_amplification."""
    if signal.public_teaser_posted:
        return False
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_FREE_CHANNEL:
        return False
    count = TelegramLog.objects.filter(purpose='teaser').count()
    template = TEASER_TEMPLATES[count % len(TEASER_TEMPLATES)]
    text = template.format(vip_link=_vip_link())
    sent = _send(text, purpose='teaser', signal_pair=signal.pair)
    if sent:
        signal.public_teaser_posted = True
        signal.save(update_fields=['public_teaser_posted'])
    return sent
