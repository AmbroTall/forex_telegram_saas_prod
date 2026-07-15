import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

TOKEN_URL = "https://www.zulutrade.com/zulutrade-gateway/auth-server/oauth/token"
OPEN_TRADES_URL = "https://www.zulutrade.com/zulutrade-gateway/trading/api/user/trades/open"
CLOSED_TRADES_URL = "https://www.zulutrade.com/zulutrade-gateway/trading/api/user/trades/history"


class ZuluTradeError(Exception):
    pass


def _load_stored_refresh_token():
    from signals.models import ZuluTradeToken
    token = ZuluTradeToken.objects.filter(pk=1).values_list('refresh_token', flat=True).first()
    return token or None


def _persist_refresh_token(value):
    from signals.models import ZuluTradeToken
    ZuluTradeToken.objects.update_or_create(pk=1, defaults={'refresh_token': value})


class ZuluTradeClient:
    """Thin wrapper around ZuluTrade's internal web-app OAuth API.

    This is not a documented public API (it's the same gateway the
    zulutrade.com web app calls), so the trade JSON field names used in
    sync.py are best-effort, reverse-engineered from a single captured
    session — not verified against a live response. If trades are being
    skipped as unparseable, check the raw payload logged by sync.py and
    adjust the candidate key lists there.

    Refresh tokens are self-healing: the latest one is persisted to the
    ZuluTradeToken DB row after every successful login (falling back to
    ZULUTRADE_REFRESH_TOKEN as a seed value the first time), so the sync
    keeps working across restarts without editing .env. If the stored
    refresh token itself is ever rejected, login() automatically falls back
    to the password grant. The login form sends a reCAPTCHA response token
    alongside this grant, but verified live: the server accepts the grant
    without one, so ZULUTRADE_USERNAME/PASSWORD alone is a working fallback.
    """

    def __init__(self, client_id=None, client_secret=None, username=None, password=None, refresh_token=None):
        self.client_id = client_id or settings.ZULUTRADE_CLIENT_ID
        self.client_secret = client_secret or settings.ZULUTRADE_CLIENT_SECRET
        self.username = username or settings.ZULUTRADE_USERNAME
        self.password = password or settings.ZULUTRADE_PASSWORD
        self.refresh_token = refresh_token or _load_stored_refresh_token() or settings.ZULUTRADE_REFRESH_TOKEN
        self.access_token = None

    def _token_request(self, data):
        resp = requests.post(
            TOKEN_URL,
            data=data,
            auth=(self.client_id, self.client_secret),
            headers={'Accept': 'application/json'},
            timeout=15,
        )
        if resp.status_code != 200:
            raise ZuluTradeError(f'ZuluTrade token request failed ({resp.status_code}): {resp.text[:300]}')
        payload = resp.json()
        self.access_token = payload['access_token']
        if payload.get('refresh_token'):
            self.refresh_token = payload['refresh_token']
            _persist_refresh_token(self.refresh_token)
        return payload

    def login(self):
        """Authenticate, preferring the non-captcha-gated refresh grant when
        a refresh token is available, and falling back to password login if
        the refresh grant is rejected (e.g. the stored token expired)."""
        if self.refresh_token:
            try:
                return self._token_request({
                    'grant_type': 'refresh_token',
                    'refresh_token': self.refresh_token,
                })
            except ZuluTradeError as exc:
                logger.warning('ZuluTrade refresh token grant failed (%s), falling back to password login', exc)

        if not self.username or not self.password:
            raise ZuluTradeError('ZuluTrade refresh token missing/invalid and no username/password configured for fallback login')
        return self._token_request({
            'grant_type': 'password',
            'username': self.username,
            'password': self.password,
            'restrictInactiveCounties': 'true',
            'demoAccountTriggered': 'false',
        })

    def get_open_trades(self):
        if not self.access_token:
            raise ZuluTradeError('Not authenticated — call login() first')
        resp = self._get_open_trades_once()
        if resp.status_code == 401:
            logger.info('ZuluTrade access token rejected mid-run, re-authenticating and retrying once')
            self.login()
            resp = self._get_open_trades_once()
        resp.raise_for_status()
        return resp.json()

    def _get_open_trades_once(self):
        return requests.get(
            OPEN_TRADES_URL,
            params={'calculateProfit': 'true'},
            headers={'Authorization': f'Bearer {self.access_token}', 'Accept': 'application/json'},
            timeout=15,
        )

    def get_closed_trades(self, max_pages=10):
        """Fetch closed/history trades, paginated. Unlike get_open_trades(),
        this is the only reliable source for trades that opened and closed
        between poll intervals — the open-trades endpoint will never show
        them since they were never open at poll time."""
        if not self.access_token:
            raise ZuluTradeError('Not authenticated — call login() first')

        results = []
        page = 0
        while page < max_pages:
            resp = self._get_closed_trades_once(page)
            if resp.status_code == 401:
                logger.info('ZuluTrade access token rejected mid-run, re-authenticating and retrying once')
                self.login()
                resp = self._get_closed_trades_once(page)
            resp.raise_for_status()
            payload = resp.json()
            content = payload.get('content') or []
            results.extend(content)
            if payload.get('last', True) or not content:
                break
            page += 1
        return results

    def _get_closed_trades_once(self, page=0):
        return requests.get(
            CLOSED_TRADES_URL,
            params={'calculateProfit': 'true', 'page': page},
            headers={'Authorization': f'Bearer {self.access_token}', 'Accept': 'application/json'},
            timeout=15,
        )

    def __enter__(self):
        self.login()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.access_token = None
