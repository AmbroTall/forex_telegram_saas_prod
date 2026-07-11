from urllib.parse import unquote

import requests
from django.conf import settings

BASE_URL = "https://www.myfxbook.com/api"


class MyfxbookError(Exception):
    pass


class MyfxbookClient:
    """Thin wrapper around Myfxbook's session-based public API.

    Trade-level detail (get-open-trades, get-history, get-gain, ...) is only
    available for accounts the logged-in user owns and has linked on
    myfxbook.com (shows up under get-my-accounts) — verified live against
    the real API. Accounts on the Watched List (get-watched-accounts) only
    expose summary gain/drawdown stats, not individual trades, so they can't
    be used as a signal source.
    """

    def __init__(self, email=None, password=None):
        self.email = email or settings.MYFXBOOK_EMAIL
        self.password = password or settings.MYFXBOOK_PASSWORD
        self.session_id = None

    def _get(self, method, **params):
        params['session'] = self.session_id
        resp = requests.get(f"{BASE_URL}/{method}", params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get('error'):
            raise MyfxbookError(data.get('message', f'Myfxbook API error calling {method}'))
        return data

    def login(self):
        resp = requests.get(f"{BASE_URL}/login.json", params={
            'email': self.email, 'password': self.password,
        }, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get('error'):
            raise MyfxbookError(data.get('message', 'Myfxbook login failed'))
        # Myfxbook returns the session token pre-percent-encoded (e.g. "%2F", "%3D%3D").
        # requests() re-encodes query params, so without unquoting here the token gets
        # double-encoded on every subsequent call and the API rejects it as invalid.
        self.session_id = unquote(data['session'])
        return self.session_id

    def logout(self):
        if not self.session_id:
            return
        try:
            self._get('logout.json')
        finally:
            self.session_id = None

    def get_watched_accounts(self):
        return self._get('get-watched-accounts.json').get('accounts', [])

    def get_my_accounts(self):
        return self._get('get-my-accounts.json').get('accounts', [])

    def get_open_trades(self, account_id):
        return self._get('get-open-trades.json', id=account_id).get('openTrades', [])

    def get_history(self, account_id):
        return self._get('get-history.json', id=account_id).get('history', [])

    def __enter__(self):
        self.login()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.logout()
