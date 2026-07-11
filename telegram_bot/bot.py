import requests
from django.conf import settings

def send_signal_to_telegram(signal, channel_type='free'):
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        return False

    channel = settings.TELEGRAM_FREE_CHANNEL if channel_type == 'free' else settings.TELEGRAM_VIP_CHANNEL

    emoji = "📈" if signal.direction == 'buy' else "📉"
    result_block = f"TP2: {signal.take_profit_2}\nTP3: {signal.take_profit_3}" if channel_type == 'vip' and signal.take_profit_2 else ""

    message = f"""
{emoji} *FX PULSE SIGNAL* {emoji}

*Pair:* #{signal.pair}
*Direction:* {signal.direction.upper()}
*Entry:* {signal.entry_price}
*Stop Loss:* {signal.stop_loss} 🔴
*TP1:* {signal.take_profit_1} 🎯
{result_block}
*R:R:* 1:{signal.risk_reward}

{"📊 " + signal.analysis[:200] if signal.analysis else ""}

⚡ _Curated by FX Pulse | t.me/fxpulse_free_
"""

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    resp = requests.post(url, json={
        'chat_id': channel,
        'text': message,
        'parse_mode': 'Markdown',
    })
    return resp.status_code == 200
