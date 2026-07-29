import logging
from email.utils import parseaddr

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMultiAlternatives, get_connection
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .tokens import email_verification_token

logger = logging.getLogger(__name__)


def _connection_for(from_email):
    """Each sender address is its own authenticated mailbox on the relay, not
    one account sending-as four addresses — so the SMTP connection has to
    carry the credentials matching whichever address is actually sending,
    not Django's single global EMAIL_HOST_USER/PASSWORD. Matched on the bare
    address (parseaddr strips the "Name <...>" wrapper DEFAULT_FROM_EMAIL
    etc. use) so formatting differences don't break the lookup."""
    addr = parseaddr(from_email)[1].lower()
    mailboxes = {
        parseaddr(settings.DEFAULT_FROM_EMAIL)[1].lower(): (settings.NOREPLY_USER, settings.NOREPLY_PASS),
        parseaddr(settings.SUPPORT_EMAIL)[1].lower(): (settings.SUPPORT_USER, settings.SUPPORT_PASS),
        parseaddr(settings.BILLING_EMAIL)[1].lower(): (settings.BILLING_USER, settings.BILLING_PASS),
        parseaddr(settings.UPDATES_EMAIL)[1].lower(): (settings.UPDATES_USER, settings.UPDATES_PASS),
    }
    user, password = mailboxes.get(addr, (settings.NOREPLY_USER, settings.NOREPLY_PASS))
    if addr not in mailboxes:
        logger.warning('No dedicated mailbox configured for from_email=%s, falling back to no-reply credentials', from_email)
    return get_connection(
        backend=settings.EMAIL_BACKEND,
        host=settings.EMAIL_HOST, port=settings.EMAIL_PORT,
        username=user, password=password,
        use_tls=settings.EMAIL_USE_TLS, use_ssl=settings.EMAIL_USE_SSL,
    )


def _send(subject, template_base, context, to_email, from_email=None, reply_to=None, list_unsubscribe_url=None, require_registered=True):
    if require_registered:
        from django.contrib.auth.models import User
        # Every automated email is tied to an account action (welcome, receipt,
        # promo, etc.) — this is a last-line guard against ever mailing an
        # address that isn't an actual registered user. Contact-form replies
        # are the one legitimate exception (see require_registered=False below),
        # since those go to whoever typed the form in, registered or not.
        if not User.objects.filter(email__iexact=to_email).exists():
            logger.warning('Refusing to send %r to unregistered address %s', template_base, to_email)
            return
    from_email = from_email or settings.DEFAULT_FROM_EMAIL
    html_body = render_to_string(f'emails/{template_base}.html', context)
    text_body = render_to_string(f'emails/{template_base}.txt', context)
    headers = {}
    if list_unsubscribe_url:
        # RFC 8058 one-click unsubscribe — Gmail/Yahoo require this for bulk
        # senders and weight its presence in inbox-vs-spam placement even
        # below that threshold. List-Unsubscribe-Post is what makes mail
        # clients show a one-click "Unsubscribe" button instead of forcing
        # the recipient to open the email and hunt for a link.
        headers['List-Unsubscribe'] = f'<{list_unsubscribe_url}>'
        headers['List-Unsubscribe-Post'] = 'List-Unsubscribe=One-Click'
    msg = EmailMultiAlternatives(
        subject, text_body, from_email, [to_email],
        reply_to=[reply_to] if reply_to else None,
        headers=headers or None,
        connection=_connection_for(from_email),
    )
    msg.attach_alternative(html_body, 'text/html')
    msg.send(fail_silently=True)


def unsubscribe_url(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f'{settings.SITE_URL}/unsubscribe/{uid}/{token}/'


def send_welcome_email(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    verify_path = f'/verify-email/{uid}/{token}/'
    verify_url = f'{request.scheme}://{request.get_host()}{verify_path}'
    _send(
        subject='Welcome to FX Pulse - confirm your email',
        template_base='welcome',
        context={'user': user, 'verify_url': verify_url},
        to_email=user.email,
    )


def send_set_password_email(user):
    """For accounts created from Telegram (no password set at all — see
    telegram_bot.inbound._get_or_create_user). Deliberately does NOT go
    through Django's PasswordResetForm, since that silently refuses to email
    users with no usable password by design — instead builds the same
    uid/token pair by hand and points at the existing password_reset_confirm
    view, which only validates the token and doesn't care about the
    account's current password state. Never emails an actual password."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    set_password_url = f'{settings.SITE_URL}/auth/reset/{uid}/{token}/'
    _send(
        subject='Set your FX Pulse password',
        template_base='set_password',
        context={'user': user, 'set_password_url': set_password_url},
        to_email=user.email,
    )


def send_receipt_email(payment, invite_link=None):
    """Payment confirmation/invoice, sent once verify_and_activate() confirms
    a Paystack transaction (subscriptions.payments). invite_link is the
    single-use VIP Telegram channel invite when one could be generated —
    absent, the email falls back to telling the user how to request one via
    the bot (see telegram_bot.access.create_vip_invite_link)."""
    user = payment.user
    sub = user.subscription
    _send(
        subject=f'FX Pulse VIP receipt - {payment.currency} {payment.amount}',
        template_base='receipt',
        context={
            'user': user,
            'months': payment.months,
            'currency': payment.currency,
            'amount': payment.amount,
            'reference': payment.reference,
            'paid_at': payment.confirmed_at,
            'expires_at': sub.expires_at,
            'invite_link': invite_link,
            'site_url': settings.SITE_URL,
        },
        to_email=user.email,
        from_email=settings.BILLING_EMAIL,
    )


def send_renewal_reminder_email(subscription, overdue=False):
    """Subscription-status notice (expiring soon or already overdue) — sent
    from BILLING_EMAIL, not UPDATES_EMAIL. Treated as transactional/
    relationship mail (it's telling an existing customer about their own
    account status) rather than marketing, so it does NOT check
    marketing_opt_out and carries no unsubscribe link — same category as a
    receipt, not a promo pitch. If that reading turns out to be wrong for
    your jurisdiction, gating it behind marketing_opt_out is a one-line
    change here."""
    user = subscription.user
    _send(
        subject=('Your FX Pulse VIP access has expired' if overdue
                  else 'Your FX Pulse VIP access expires soon'),
        template_base='renewal_reminder',
        context={
            'user': user,
            'overdue': overdue,
            'expires_at': subscription.expires_at,
            'renew_url': f'{settings.SITE_URL}/subscriptions/plans/',
        },
        to_email=user.email,
        from_email=settings.BILLING_EMAIL,
    )


def send_referral_reward_email(referral):
    """Tells the referrer they've earned a reward — sent once, when
    subscriptions.payments.verify_and_activate flips a Referral to
    'eligible' (the referred user's first VIP payment just confirmed).
    Payout itself is manual/admin-verified (see subscriptions.admin), so
    this is a notification, not a payment confirmation."""
    _send(
        subject=f"You earned KES {referral.reward_amount_kes} - referral reward",
        template_base='referral_reward',
        context={
            'user': referral.referrer,
            'referred_username': referral.referred_user.username,
            'reward_amount_kes': referral.reward_amount_kes,
        },
        to_email=referral.referrer.email,
        from_email=settings.BILLING_EMAIL,
    )


def send_contact_notification(name, email, message):
    # Goes to our own support inbox, not necessarily a registered user's
    # address, so the require_registered guard in _send() doesn't apply here.
    _send(
        subject=f'Contact form: {name}',
        template_base='contact_notification',
        context={'name': name, 'email': email, 'message': message},
        to_email=settings.SUPPORT_EMAIL,
        from_email=settings.SUPPORT_EMAIL,
        reply_to=email,
        require_registered=False,
    )


def send_contact_autoreply(name, email, message):
    # Replies to whoever filled in the contact form, registered or not, so
    # the require_registered guard in _send() doesn't apply here.
    _send(
        subject="We got your message - FX Pulse",
        template_base='contact_autoreply',
        context={'name': name, 'message': message},
        to_email=email,
        from_email=settings.SUPPORT_EMAIL,
        require_registered=False,
    )


def send_contact_reply(contact_message, body):
    """Manual reply typed into the admin messages UI
    (core.contact_messages.message_detail) to a Contact-Us submission
    (core.models.ContactMessage). Skips _send()'s template loading and
    require_registered guard — the submitter isn't necessarily a registered
    user — and lets send() raise (fail_silently=False) so the admin view can
    show "couldn't send" instead of silently losing the reply."""
    subject = 'Re: your message to FX Pulse'
    msg = EmailMultiAlternatives(
        subject, body, settings.SUPPORT_EMAIL, [contact_message.email],
        connection=_connection_for(settings.SUPPORT_EMAIL),
    )
    msg.send(fail_silently=False)


def send_inbox_reply(inbound_email, body):
    """Manual reply typed into the admin inbox (core.inbox.inbox_detail) to a
    message received via Resend's inbound webhook. Unlike every other sender
    here this isn't a templated notification to a registered user — the
    original sender may not have an account at all — so it skips _send()'s
    template loading and require_registered guard, and (unlike every
    fail_silently=True automated send above) lets send() raise so the admin
    view can show "couldn't send" instead of silently losing the reply."""
    from_email = inbound_email.to_email or settings.SUPPORT_EMAIL
    headers = {}
    if inbound_email.in_reply_to:
        headers['In-Reply-To'] = inbound_email.in_reply_to
        headers['References'] = inbound_email.in_reply_to
    subject = inbound_email.subject or '(no subject)'
    if not subject.lower().startswith('re:'):
        subject = f'Re: {subject}'
    msg = EmailMultiAlternatives(
        subject, body, from_email, [inbound_email.from_email],
        headers=headers or None,
        connection=_connection_for(from_email),
    )
    msg.send(fail_silently=False)


def send_promo_email(user):
    """VIP upgrade pitch for a free-tier user — the only email that ever
    carries marketing content, so the only one sent from UPDATES_EMAIL and
    the only one gated on marketing_opt_out / carrying List-Unsubscribe.
    No `request` needed (unlike send_welcome_email) since this runs from a
    Celery task, not an HTTP view — uses settings.SITE_URL instead.
    All numbers are real, live stats (core.views._stats), never fabricated."""
    sub = getattr(user, 'subscription', None)
    if sub and sub.marketing_opt_out:
        return False
    from .views import _stats  # local import: avoids a circular import at module load time
    stats = _stats()
    unsub_url = unsubscribe_url(user)
    _send(
        subject=f"You're missing {stats['win_rate']}% win rate signals - upgrade to VIP",
        template_base='promo',
        context={
            'user': user,
            'vip_url': f'{settings.SITE_URL}/subscriptions/plans/',
            'win_rate': stats['win_rate'],
            'total_pips': stats['total_pips'],
            'total_signals': stats['total_signals'],
            'unsubscribe_url': unsub_url,
        },
        to_email=user.email,
        from_email=settings.UPDATES_EMAIL,
        list_unsubscribe_url=unsub_url,
    )
    return True
