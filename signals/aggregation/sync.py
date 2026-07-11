import logging
from decimal import Decimal, InvalidOperation

from django.conf import settings

from signals.models import Signal, SourcePlatform, SourceTrader
from telegram_bot.bot import send_signal_to_telegram

from .myfxbook import MyfxbookClient, MyfxbookError
from .zulutrade import ZuluTradeClient, ZuluTradeError

logger = logging.getLogger(__name__)

_ZULU_PAIR_KEYS = ('symbol', 'currency', 'instrument', 'pair')
_ZULU_ENTRY_KEYS = ('openPrice', 'entryPrice', 'openRate')
_ZULU_SL_KEYS = ('stopLoss', 'sl')
_ZULU_TP_KEYS = ('takeProfit', 'tp', 'takeProfit1', 'tp1')
_ZULU_TICKET_KEYS = ('id', 'tradeId', 'orderId', 'ticket')
_ZULU_PROVIDER_ID_KEYS = ('providerId', 'systemId', 'strategyId', 'traderId', 'zuluTraderId')
_ZULU_PROVIDER_NAME_KEYS = ('providerName', 'systemName', 'strategyName', 'traderName', 'providerUsername')
_ZULU_ACTION_KEYS = ('action', 'side', 'direction', 'type')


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
    action = str(_zulu_first(trade, _ZULU_ACTION_KEYS) or '').strip().lower()
    return 'sell' if action in ('sell', 's', 'short', '1') else 'buy'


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

                trader, _ = SourceTrader.objects.update_or_create(
                    platform=platform,
                    external_account_id=account_id,
                    defaults={
                        'username': account.get('name', account_id),
                        'display_name': account.get('name', account_id),
                        'win_rate': win_rate,
                        'total_signals': len(history),
                        'verified': True,
                    },
                )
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
                ticket = str(_zulu_first(trade, _ZULU_TICKET_KEYS) or '')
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

                if Signal.objects.filter(source_trader=trader, external_id=ticket).exists():
                    continue

                pair = _zulu_first(trade, _ZULU_PAIR_KEYS)
                entry = _to_decimal(_zulu_first(trade, _ZULU_ENTRY_KEYS))
                sl = _to_decimal(_zulu_first(trade, _ZULU_SL_KEYS))
                tp1 = _to_decimal(_zulu_first(trade, _ZULU_TP_KEYS))
                if not pair or entry is None or sl is None or tp1 is None:
                    logger.warning('Skipping unparseable ZuluTrade trade %s: %s', ticket, trade)
                    skipped += 1
                    continue

                signal = Signal.objects.create(
                    source_trader=trader,
                    pair=pair,
                    direction=_zulu_direction(trade),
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
    except ZuluTradeError as exc:
        logger.error('ZuluTrade sync failed: %s', exc)
        return {'created': created, 'skipped': skipped, 'error': str(exc)}

    return {'created': created, 'skipped': skipped}
