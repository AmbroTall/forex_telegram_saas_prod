import logging
import re

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# Legacy Telegram Markdown (parse_mode=Markdown) has no escape sequence for
# reserved characters — unlike MarkdownV2, a backslash doesn't help. Any
# unpaired _, *, ` or [ in free text (e.g. an admin's analysis note) makes
# Telegram reject the entire message with "can't parse entities", so these
# are stripped rather than escaped.
_MARKDOWN_RESERVED = re.compile(r'[_*`\[\]]')


def _sanitize(text):
    return _MARKDOWN_RESERVED.sub('', text)


def send_signal_to_telegram(signal, channel_type='free'):
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        return False

    channel = settings.TELEGRAM_FREE_CHANNEL if channel_type == 'free' else settings.TELEGRAM_VIP_CHANNEL

    emoji = "📈" if signal.direction == 'buy' else "📉"
    result_lines = []
    if channel_type == 'vip' and signal.take_profit_2:
        result_lines.append(f"TP2: {signal.take_profit_2}")
    if channel_type == 'vip' and signal.take_profit_3:
        result_lines.append(f"TP3: {signal.take_profit_3}")
    result_block = "\n".join(result_lines)
    analysis = _sanitize(signal.analysis)[:200] if signal.analysis else ""
    estimated_note = "\n_(FX Pulse levels)_" if signal.sl_tp_estimated else ""

    message = f"""
{emoji} *FX PULSE SIGNAL* {emoji}

*Pair:* #{_sanitize(signal.pair)}
*Direction:* {signal.direction.upper()}
*Entry:* {signal.entry_price}
*Stop Loss:* {signal.stop_loss} 🔴
*TP1:* {signal.take_profit_1} 🎯
{result_block}
*R:R:* 1:{signal.risk_reward}
{estimated_note}

{"📊 " + analysis if analysis else ""}

⚡ Curated by FX Pulse
🌐 {settings.SITE_URL}
"""

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    resp = requests.post(url, json={
        'chat_id': channel,
        'text': message,
        'parse_mode': 'Markdown',
    })
    if resp.status_code != 200:
        logger.error('Telegram sendMessage failed (%s) for signal %s on %s channel: %s',
                     resp.status_code, signal.pk, channel_type, resp.text[:300])
    return resp.status_code == 200
