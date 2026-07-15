import requests
from django.conf import settings

PAYSTACK_BASE = 'https://api.paystack.co'


class PaystackError(Exception):
    pass


def _headers():
    return {'Authorization': f'Bearer {settings.PAYSTACK_SECRET_KEY}', 'Content-Type': 'application/json'}


def initialize_transaction(email, amount, reference, currency='USD', channels=None, callback_url=None):
    """Create a pending Paystack transaction and return the hosted checkout
    URL to send the payer to.

    M-Pesa only works through Paystack's 'mobile_money' channel on a
    KES-denominated transaction — Safaricom's STK push needs a KES amount to
    charge the phone, so a USD transaction can only ever offer card payment
    regardless of what `channels` requests. Callers pick currency='KES' with
    channels=['card', 'mobile_money'] for Kenyan payers, currency='USD' with
    channels=['card'] otherwise (see subscriptions.views.checkout).
    """
    payload = {
        'email': email,
        'amount': int(round(amount * 100)),  # smallest currency unit — cents for both USD and KES
        'currency': currency,
        'reference': reference,
    }
    if channels:
        payload['channels'] = channels
    if callback_url:
        payload['callback_url'] = callback_url
    resp = requests.post(f'{PAYSTACK_BASE}/transaction/initialize', headers=_headers(), json=payload, timeout=15)
    data = resp.json()
    if not data.get('status'):
        raise PaystackError(data.get('message', f'Paystack initialize failed ({resp.status_code})'))
    return data['data']  # {authorization_url, access_code, reference}


def verify_transaction(reference):
    resp = requests.get(f'{PAYSTACK_BASE}/transaction/verify/{reference}', headers=_headers(), timeout=15)
    data = resp.json()
    if not data.get('status'):
        raise PaystackError(data.get('message', f'Paystack verify failed ({resp.status_code})'))
    return data['data']  # {status: 'success'/'failed'/'abandoned'/..., amount, currency, ...}
