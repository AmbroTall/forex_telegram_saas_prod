import base64
import hashlib
import hmac
import json
import logging
import time
from email.utils import parseaddr

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import InboundEmail

logger = logging.getLogger(__name__)

WEBHOOK_TOLERANCE_SECONDS = 5 * 60


def _verify_svix_signature(request):
    """Resend signs inbound webhooks the way Svix signs all its webhooks:
    HMAC-SHA256 over "{id}.{timestamp}.{body}", keyed by the base64 payload
    of the whsec_ secret from the Resend dashboard. Verified by hand instead
    of via the `svix` package since this repo has no requirements.txt yet
    (see CLAUDE.md) and every other webhook here (subscriptions.views.
    paystack_webhook) already does its own manual HMAC check the same way."""
    secret = settings.RESEND_WEBHOOK_SECRET
    if not secret:
        return False
    svix_id = request.headers.get('svix-id', '')
    svix_timestamp = request.headers.get('svix-timestamp', '')
    svix_signature = request.headers.get('svix-signature', '')
    if not (svix_id and svix_timestamp and svix_signature):
        return False
    try:
        if abs(time.time() - int(svix_timestamp)) > WEBHOOK_TOLERANCE_SECONDS:
            return False
    except ValueError:
        return False

    signed_content = f"{svix_id}.{svix_timestamp}.{request.body.decode()}"
    secret_payload = secret.split('_', 1)[1] if secret.startswith('whsec_') else secret
    secret_bytes = base64.b64decode(secret_payload)
    expected = base64.b64encode(
        hmac.new(secret_bytes, signed_content.encode(), hashlib.sha256).digest()
    ).decode()

    for part in svix_signature.split(' '):
        if ',' not in part:
            continue
        version, sig = part.split(',', 1)
        if version == 'v1' and hmac.compare_digest(sig, expected):
            return True
    return False


@csrf_exempt
@require_POST
def resend_inbound_webhook(request):
    """Receives Resend's "email.received" event for mail sent to an inbound
    address (Resend dashboard -> Webhooks, once inbound routing/MX is set up
    for that address) and stores it as an InboundEmail for the /admin/inbox/
    UI (core.inbox). Field names below are Resend's documented shape as of
    this writing — raw_payload is stored regardless of whether parsing below
    guesses a field name right, so nothing is lost if their schema differs;
    check a real captured payload (Django admin -> Inbound emails -> a row's
    raw_payload) against this parsing if fields show up blank."""
    if not _verify_svix_signature(request):
        logger.warning('Resend inbound webhook: signature mismatch or missing, rejecting')
        return HttpResponse(status=401)

    try:
        payload = json.loads(request.body)
    except ValueError:
        logger.warning('Resend inbound webhook: unparseable body')
        return HttpResponse(status=400)

    # Always 200 once the signature checks out, even for event types we
    # don't act on — like Paystack, Resend/Svix retries on non-2xx, which
    # would just replay events we're deliberately ignoring.
    if payload.get('type') != 'email.received':
        return HttpResponse(status=200)

    data = payload.get('data', {})
    message_id = data.get('email_id') or data.get('message_id') or data.get('id') or ''

    if message_id and InboundEmail.objects.filter(message_id=message_id).exists():
        return HttpResponse(status=200)

    from_name, from_email = parseaddr(data.get('from', '') or '')
    to_field = data.get('to')
    if isinstance(to_field, list):
        to_email = to_field[0] if to_field else ''
    else:
        to_email = to_field or ''
    _, to_email = parseaddr(to_email) if to_email else ('', '')

    headers = {
        h.get('name', '').lower(): h.get('value', '')
        for h in data.get('headers', []) or []
        if isinstance(h, dict)
    }

    InboundEmail.objects.create(
        message_id=message_id or None,
        from_email=from_email,
        from_name=from_name,
        to_email=to_email,
        subject=data.get('subject', '') or '',
        text_body=data.get('text', '') or '',
        html_body=data.get('html', '') or '',
        in_reply_to=headers.get('message-id', ''),
        raw_payload=payload,
    )
    return HttpResponse(status=200)
