import logging
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from django.conf import settings

from signals.models import Signal, SourcePlatform, SourceTrader
from telegram_bot.bot import send_signal_to_telegram
from telegram_bot.marketing import send_signal_teaser, send_win_amplification

from .myfxbook import MyfxbookClient, MyfxbookError
from .zulutrade import ZuluTradeClient, ZuluTradeError

logger = logging.getLogger(__name__)

_ZULU_PAIR_KEYS = ('currencyName', 'symbol', 'currency', 'instrument', 'pair')
_ZULU_ENTRY_KEYS = ('entryRate', 'openPrice', 'entryPrice', 'openRate', 'priceOpen')
# 'stop'/'limit' confirmed live against a real open trade payload (2026-07-14) —
# takes priority over the earlier reverse-engineered guesses.
_ZULU_SL_KEYS = ('stop', 'stopLoss', 'sl')
_ZULU_TP_KEYS = ('limit', 'takeProfit', 'tp', 'takeProfit1', 'tp1')
# 'brokerTicket'/'providerTicket' confirmed live as the real per-trade
# identifiers — the generic 'id' field is always 0 in practice, which is
# also why it must stay last: _zulu_first would otherwise happily return
# that 0 as "the" ticket.
_ZULU_TICKET_KEYS = ('brokerTicket', 'providerTicket', 'tradeId', 'orderId', 'ticket', 'id')
_ZULU_OPEN_TIME_KEYS = ('dateTime', 'dateOpen', 'openTime')
_ZULU_PROVIDER_ID_KEYS = ('providerId', 'systemId', 'strategyId', 'traderId', 'zuluTraderId')
_ZULU_PROVIDER_NAME_KEYS = ('providerName', 'systemName', 'strategyName', 'traderName', 'providerUsername')
_ZULU_ACTION_KEYS = ('action', 'side', 'direction', 'type')
_ZULU_CLOSE_PRICE_KEYS = ('priceClosed', 'closePrice')
_ZULU_CLOSE_PAIR_KEYS = ('currency',) + _ZULU_PAIR_KEYS
_ZULU_PIPS_KEYS = ('pips', 'totalAccumulatedPips')
_ZULU_PNL_KEYS = ('netPnl', 'grossPnl', 'totalAccumulatedPnl')


def _to_decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError):
        return None


def _win_rate(history):
    closed = [h for h in history if h.get('profit') is not None]
    if not closed:
        return Decimal('0')
    wins = sum(1 for h in closed if _to_decimal(h.get('profit')) and _to_decimal(h['profit']) > 0)
    return (Decimal(wins) / Decimal(len(closed)) * 100).quantize(Decimal('0.01'))


def _direction(trade):
    action = str(trade.get('action', '')).strip().lower()
    return 'sell' if action.startswith('sell') else 'buy'


def _zulu_first(trade, keys):
    for key in keys:
        if trade.get(key) not in (None, ''):
            return trade[key]
    return None


def _zulu_direction(trade):
    # 'tradeType' (e.g. 'SELL'/'BUY') confirmed live as reliable; prefer it
    # over the 'side' boolean, whose true/false meaning is unverified and
    # was observed resolving every trade to 'buy' regardless of direction.
    trade_type = str(trade.get('tradeType', '')).strip().lower()
    if trade_type:
        return 'sell' if trade_type.startswith('sell') else 'buy'
    action = str(_zulu_first(trade, _ZULU_ACTION_KEYS) or '').strip().lower()
    return 'sell' if action in ('sell', 's', 'short', '1') else 'buy'


def _zulu_ticket(trade):
    # A raw value of 0 (seen live in the unreliable generic 'id' field) is a
    # legitimate falsy value, not "absent" — `or ''` would incorrectly drop
    # it, so check against None/'' explicitly instead of truthiness.
    raw = _zulu_first(trade, _ZULU_TICKET_KEYS)
    return str(raw) if raw not in (None, '') else ''


def _zulu_price_or_none(trade, keys, entry=None):
    # 0.0 was observed live meaning "no SL/TP set on this trade", not a real
    # zero price — treat it the same as missing rather than storing it.
    #
    # Also observed live: some trades (two different providers, same session)
    # returned stop=0.69411/limit=1.69411 verbatim — exactly 1.0 apart,
    # identical across different entry prices (1.19534 and 1.19549). That's a
    # ZuluTrade-side sentinel/placeholder for "not set", not a real price —
    # a real SL/TP is never ~50,000 pips from entry. Reject anything more
    # than 5% away from entry (generous even for a wide swing trade) rather
    # than trust it blindly.
    value = _to_decimal(_zulu_first(trade, keys))
    if not value:
        return None
    if entry and abs(value - entry) > entry * Decimal('0.05'):
        return None
    return value


def _find_duplicate_signal(trader, pair, direction, entry, opened_at):
    """Belt-and-suspenders guard against re-recording the same real trade
    under a different external_id — which is exactly what happened when the
    ticket-field priority changed (see _ZULU_TICKET_KEYS). Matches on the
    trade's actual identity (trader/pair/direction/entry price, opened within
    a few minutes of each other) rather than trusting external_id alone.
    Self-heals the found signal's external_id to the current ticket so future
    syncs converge on one consistent identifier instead of drifting again."""
    window = timedelta(minutes=5)
    return Signal.objects.filter(
        source_trader=trader, pair=pair, direction=direction, entry_price=entry,
        opened_at__gte=opened_at - window, opened_at__lte=opened_at + window,
    ).first()


def _update_floating_pnl(signal, trade):
    """Refresh unrealized P&L from ZuluTrade's floatingPips/floatingPnl on
    every sync cycle — this is what the live-PNL widget on the site reads."""
    pips = _to_decimal(trade.get('floatingPips'))
    pnl = _to_decimal(trade.get('floatingPnl'))
    if pips is None and pnl is None:
        return
    signal.floating_pips = pips
    signal.floating_pnl = pnl
    signal.floating_updated_at = datetime.now(tz=dt_timezone.utc)
    signal.save(update_fields=['floating_pips', 'floating_pnl', 'floating_updated_at'])


# Synthetic risk levels used only when ZuluTrade provides no real SL/TP for a
# trade (confirmed live to happen — some trades have stop=0/limit=0). TP1 is
# a conservative 1:1 lock-in; TP2 is the 1:3 stretch target. Not the source
# trader's real levels — Signal.sl_tp_estimated marks these so displays can
# show them as platform-estimated rather than implying they're the trader's own.
_SYNTHETIC_SL_PIPS = Decimal('30')
_SYNTHETIC_TP1_PIPS = Decimal('30')
_SYNTHETIC_TP2_PIPS = Decimal('90')


def _pip_size(pair):
    return Decimal('0.01') if 'JPY' in pair.upper() else Decimal('0.0001')


def _synthetic_sl_tp(entry, direction, pair):
    pip = _pip_size(pair)
    sign = Decimal('1') if direction == 'buy' else Decimal('-1')
    sl = entry - sign * _SYNTHETIC_SL_PIPS * pip
    tp1 = entry + sign * _SYNTHETIC_TP1_PIPS * pip
    tp2 = entry + sign * _SYNTHETIC_TP2_PIPS * pip
    return sl, tp1, tp2


def _zulu_history_direction(trade):
    trade_type = str(trade.get('tradeType', '')).strip().lower()
    return 'sell' if trade_type.startswith('sell') else 'buy'


def _from_epoch_ms(value):
    try:
        millis = int(value)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(millis / 1000, tz=dt_timezone.utc)


def _zulu_result_from_pnl(pnl):
    if pnl is None:
        return 'pending'
    if pnl > 0:
        return 'win'
    if pnl < 0:
        return 'loss'
    return 'breakeven'


def sync_myfxbook_signals():
    """Pull open trades from Myfxbook accounts the configured account owns
    and has linked (get-my-accounts), filter by SIGNAL_MIN_WIN_RATE, create
    Signal objects for new trades, and post them to Telegram.

    Trade-level detail is only available for owned/linked accounts, not
    accounts on the Watched List — verified live against the real API.
    """
    if not settings.MYFXBOOK_EMAIL or not settings.MYFXBOOK_PASSWORD:
        logger.warning('Myfxbook credentials not configured, skipping sync')
        return {'created': 0, 'skipped': 0, 'accounts': 0, 'error': 'not_configured'}

    platform, _ = SourcePlatform.objects.get_or_create(
        name='Myfxbook', defaults={'url': 'https://www.myfxbook.com'})

    created = 0
    skipped = 0
    accounts_synced = 0

    try:
        with MyfxbookClient() as client:
            accounts = client.get_my_accounts()
            if not accounts:
                logger.warning('No Myfxbook accounts linked under get-my-accounts, nothing to sync')
                return {'created': 0, 'skipped': 0, 'accounts': 0, 'error': 'no_linked_accounts'}
            for account in accounts:
                account_id = str(account.get('id'))
                if not account_id:
                    continue

                history = client.get_history(account_id)
                win_rate = _win_rate(history)
                if win_rate < Decimal(str(settings.SIGNAL_MIN_WIN_RATE)):
                    continue

                # Myfxbook's API only ever returns accounts we own/link (see
                # docstring above) — the account "name" is a real personal
                # identity, not a third-party trader's public handle, so it
                # must never be used as the public-facing display_name/
                # username. Assign a stable curated label instead, set once
                # on creation and never overwritten by later syncs.
                trader = SourceTrader.objects.filter(
                    platform=platform, external_account_id=account_id).first()
                if trader is None:
                    existing_count = SourceTrader.objects.filter(platform=platform).count()
                    label = 'FX Pulse Verified Trader' if existing_count == 0 else f'FX Pulse Verified Trader {existing_count + 1}'
                    trader = SourceTrader.objects.create(
                        platform=platform,
                        external_account_id=account_id,
                        username=label,
                        display_name=label,
                        win_rate=win_rate,
                        total_signals=len(history),
                        verified=True,
                    )
                else:
                    trader.win_rate = win_rate
                    trader.total_signals = len(history)
                    trader.verified = True
                    trader.save(update_fields=['win_rate', 'total_signals', 'verified'])
                accounts_synced += 1

                for trade in client.get_open_trades(account_id):
                    ticket = str(trade.get('id') or trade.get('openTime') or '')
                    if not ticket:
                        skipped += 1
                        continue
                    if Signal.objects.filter(source_trader=trader, external_id=ticket).exists():
                        continue

                    entry = _to_decimal(trade.get('openPrice'))
                    sl = _to_decimal(trade.get('sl'))
                    tp1 = _to_decimal(trade.get('tp'))
                    pair = trade.get('symbol', '')
                    if not pair or entry is None or sl is None or tp1 is None:
                        logger.warning('Skipping unparseable Myfxbook trade %s: %s', ticket, trade)
                        skipped += 1
                        continue

                    signal = Signal.objects.create(
                        source_trader=trader,
                        pair=pair,
                        direction=_direction(trade),
                        entry_price=entry,
                        stop_loss=sl,
                        take_profit_1=tp1,
                        tier='vip',
                        status='open',
                        external_id=ticket,
                    )
                    created += 1

                    sent = send_signal_to_telegram(signal, channel_type='vip')
                    signal.telegram_sent = bool(sent)
                    signal.save(update_fields=['telegram_sent'])
    except MyfxbookError as exc:
        logger.error('Myfxbook sync failed: %s', exc)
        return {'created': created, 'skipped': skipped, 'accounts': accounts_synced, 'error': str(exc)}

    return {'created': created, 'skipped': skipped, 'accounts': accounts_synced}


def sync_zulutrade_signals():
    """Pull open trades from the configured ZuluTrade account — which
    auto-mirrors trades from the traders you follow on ZuluTrade — and create
    a Signal for any trade not already recorded, grouped by source trader
    where the payload identifies one.

    The trade JSON field names are best-effort (see _ZULU_*_KEYS above) since
    this gateway isn't a documented public API. If trades are logged as
    "unparseable", inspect the logged raw payload and add the real key names
    to those lists.
    """
    if not settings.ZULUTRADE_CLIENT_ID or not settings.ZULUTRADE_CLIENT_SECRET:
        logger.warning('ZuluTrade OAuth client id/secret not configured, skipping sync')
        return {'created': 0, 'skipped': 0, 'error': 'not_configured'}
    if not settings.ZULUTRADE_REFRESH_TOKEN and not (settings.ZULUTRADE_USERNAME and settings.ZULUTRADE_PASSWORD):
        logger.warning('ZuluTrade credentials not configured, skipping sync')
        return {'created': 0, 'skipped': 0, 'error': 'not_configured'}

    platform, _ = SourcePlatform.objects.get_or_create(
        name='ZuluTrade', defaults={'url': 'https://www.zulutrade.com'})

    created = 0
    skipped = 0

    try:
        with ZuluTradeClient() as client:
            trades = client.get_open_trades()
            if isinstance(trades, dict):
                trades = trades.get('trades') or trades.get('content') or trades.get('data') or []

            for trade in trades:
                ticket = _zulu_ticket(trade)
                if not ticket:
                    logger.warning('Skipping ZuluTrade trade with no identifiable id: %s', trade)
                    skipped += 1
                    continue

                provider_id = str(_zulu_first(trade, _ZULU_PROVIDER_ID_KEYS) or 'unknown')
                provider_name = _zulu_first(trade, _ZULU_PROVIDER_NAME_KEYS) or f'ZuluTrade Trader {provider_id}'

                trader, _ = SourceTrader.objects.get_or_create(
                    platform=platform,
                    external_account_id=provider_id,
                    defaults={'username': provider_name, 'display_name': provider_name},
                )

                existing = Signal.objects.filter(source_trader=trader, external_id=ticket).first()
                if existing:
                    # Already tracked — just refresh unrealized P&L for the
                    # live-PNL display rather than re-creating.
                    _update_floating_pnl(existing, trade)
                    continue

                pair = _zulu_first(trade, _ZULU_PAIR_KEYS)
                entry = _to_decimal(_zulu_first(trade, _ZULU_ENTRY_KEYS))
                sl = _zulu_price_or_none(trade, _ZULU_SL_KEYS, entry=entry)
                tp1 = _zulu_price_or_none(trade, _ZULU_TP_KEYS, entry=entry)
                if not pair or entry is None:
                    logger.warning('Skipping unparseable ZuluTrade trade %s: %s', ticket, trade)
                    skipped += 1
                    continue
                direction = _zulu_direction(trade)
                opened_at = _from_epoch_ms(_zulu_first(trade, _ZULU_OPEN_TIME_KEYS)) or datetime.now(tz=dt_timezone.utc)

                dup = _find_duplicate_signal(trader, pair, direction, entry, opened_at)
                if dup:
                    # Same real trade, different ticket string than last time —
                    # converge on the new ticket so future syncs stop drifting.
                    if dup.external_id != ticket:
                        logger.info('ZuluTrade trade %s matches existing signal %s by identity, not ticket — updating external_id', ticket, dup.pk)
                        dup.external_id = ticket
                        dup.save(update_fields=['external_id'])
                    continue

                tp2 = None
                estimated = False
                if sl is None and tp1 is None:
                    sl, tp1, tp2 = _synthetic_sl_tp(entry, direction, pair)
                    estimated = True
                    logger.info('ZuluTrade trade %s has no real SL/TP — using synthetic 30-pip SL, 1:1/1:3 TP: %s', ticket, trade)
                elif sl is None or tp1 is None:
                    # Only one side missing is an unobserved shape — don't guess.
                    logger.warning('ZuluTrade trade %s has partial SL/TP fields, recording without them: %s', ticket, trade)
                else:
                    logger.warning('ZuluTrade trade %s parsed sl=%s tp1=%s from raw payload: %s', ticket, sl, tp1, trade)

                signal = Signal.objects.create(
                    source_trader=trader,
                    pair=pair,
                    direction=direction,
                    entry_price=entry,
                    stop_loss=sl,
                    take_profit_1=tp1,
                    take_profit_2=tp2,
                    tier='vip',
                    status='open',
                    opened_at=opened_at,
                    external_id=ticket,
                    sl_tp_estimated=estimated,
                )
                created += 1
                _update_floating_pnl(signal, trade)

                sent = send_signal_to_telegram(signal, channel_type='vip')
                signal.telegram_sent = bool(sent)
                signal.save(update_fields=['telegram_sent'])
                send_signal_teaser(signal)
    except ZuluTradeError as exc:
        logger.error('ZuluTrade sync failed: %s', exc)
        return {'created': created, 'skipped': skipped, 'error': str(exc)}

    return {'created': created, 'skipped': skipped}


def sync_zulutrade_closed_trades():
    """Pull closed/history trades from the configured ZuluTrade account and
    reconcile them into Signal rows.

    This exists because the open-trades endpoint is inherently racy: a trade
    that opens and closes between poll intervals is never seen as "open" and
    would otherwise be lost entirely. The history endpoint is the only
    reliable source of truth for what actually happened. It doesn't include
    the original SL/TP levels though, so trades first discovered here are
    recorded with stop_loss/take_profit_1 left null rather than guessed.

    Trades already tracked (created while still open, with real SL/TP) are
    updated in place with their real outcome instead of being duplicated.
    Newly-discovered closed trades are not posted to Telegram — they're
    already-resolved history, not an actionable entry to alert subscribers
    about.
    """
    if not settings.ZULUTRADE_CLIENT_ID or not settings.ZULUTRADE_CLIENT_SECRET:
        logger.warning('ZuluTrade OAuth client id/secret not configured, skipping sync')
        return {'created': 0, 'updated': 0, 'skipped': 0, 'error': 'not_configured'}
    if not settings.ZULUTRADE_REFRESH_TOKEN and not (settings.ZULUTRADE_USERNAME and settings.ZULUTRADE_PASSWORD):
        logger.warning('ZuluTrade credentials not configured, skipping sync')
        return {'created': 0, 'updated': 0, 'skipped': 0, 'error': 'not_configured'}

    platform, _ = SourcePlatform.objects.get_or_create(
        name='ZuluTrade', defaults={'url': 'https://www.zulutrade.com'})

    created = 0
    updated = 0
    skipped = 0

    try:
        with ZuluTradeClient() as client:
            trades = client.get_closed_trades()

            for trade in trades:
                ticket = _zulu_ticket(trade)
                if not ticket:
                    logger.warning('Skipping ZuluTrade history trade with no identifiable id: %s', trade)
                    skipped += 1
                    continue

                provider_id = str(_zulu_first(trade, _ZULU_PROVIDER_ID_KEYS) or 'unknown')
                provider_name = _zulu_first(trade, _ZULU_PROVIDER_NAME_KEYS) or f'ZuluTrade Trader {provider_id}'

                trader, _ = SourceTrader.objects.get_or_create(
                    platform=platform,
                    external_account_id=provider_id,
                    defaults={'username': provider_name, 'display_name': provider_name},
                )

                pnl = _to_decimal(_zulu_first(trade, _ZULU_PNL_KEYS))
                pips = _to_decimal(_zulu_first(trade, _ZULU_PIPS_KEYS))
                result = _zulu_result_from_pnl(pnl)
                closed_at = _from_epoch_ms(trade.get('dateClosed'))

                existing = Signal.objects.filter(source_trader=trader, external_id=ticket).first()
                if existing:
                    if existing.status != 'closed':
                        existing.status = 'closed'
                        existing.result = result
                        existing.pips_gained = int(pips) if pips is not None else existing.pips_gained
                        existing.closed_at = closed_at
                        existing.save(update_fields=['status', 'result', 'pips_gained', 'closed_at'])
                        updated += 1
                        if existing.result == 'win':
                            send_win_amplification(existing)
                    continue

                pair = _zulu_first(trade, _ZULU_CLOSE_PAIR_KEYS)
                entry = _to_decimal(_zulu_first(trade, _ZULU_ENTRY_KEYS))
                opened_at = _from_epoch_ms(trade.get('dateOpen')) or datetime.now(tz=dt_timezone.utc)
                if not pair or entry is None:
                    logger.warning('Skipping unparseable ZuluTrade history trade %s: %s', ticket, trade)
                    skipped += 1
                    continue
                direction = _zulu_history_direction(trade)

                dup = _find_duplicate_signal(trader, pair, direction, entry, opened_at)
                if dup:
                    if dup.external_id != ticket:
                        logger.info('ZuluTrade history trade %s matches existing signal %s by identity, not ticket — updating external_id', ticket, dup.pk)
                        dup.external_id = ticket
                        dup.save(update_fields=['external_id'])
                    continue

                signal = Signal.objects.create(
                    source_trader=trader,
                    pair=pair,
                    direction=direction,
                    entry_price=entry,
                    stop_loss=None,
                    take_profit_1=None,
                    tier='vip',
                    status='closed',
                    result=result,
                    pips_gained=int(pips) if pips is not None else 0,
                    opened_at=opened_at,
                    closed_at=closed_at,
                    external_id=ticket,
                )
                created += 1
                if signal.result == 'win':
                    send_win_amplification(signal)
    except ZuluTradeError as exc:
        logger.error('ZuluTrade closed-trade sync failed: %s', exc)
        return {'created': created, 'updated': updated, 'skipped': skipped, 'error': str(exc)}

    return {'created': created, 'updated': updated, 'skipped': skipped}
