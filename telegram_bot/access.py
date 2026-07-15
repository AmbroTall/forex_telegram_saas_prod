import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def create_vip_invite_link():
    """One-time-use invite link to the private VIP channel, handed out only
    after payment confirms. Requires the bot to hold 'Invite Users via Link'
    admin permission on that channel (granted when it was added as admin)."""
    token = settings.TELEGRAM_BOT_TOKEN
    channel = settings.TELEGRAM_VIP_CHANNEL
    if not token or not channel:
        return None
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/createChatInviteLink",
        json={'chat_id': channel, 'member_limit': 1, 'name': 'VIP access — paid'},
        timeout=15,
    )
    data = resp.json()
    if not data.get('ok'):
        logger.error('createChatInviteLink failed: %s', data)
        return None
    return data['result']['invite_link']
