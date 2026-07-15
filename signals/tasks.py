from celery import shared_task

from signals.aggregation.sync import sync_myfxbook_signals, sync_zulutrade_closed_trades, sync_zulutrade_signals


@shared_task
def sync_myfxbook_signals_task():
    return sync_myfxbook_signals()


@shared_task
def sync_zulutrade_signals_task():
    return sync_zulutrade_signals()


@shared_task
def sync_zulutrade_closed_trades_task():
    return sync_zulutrade_closed_trades()
