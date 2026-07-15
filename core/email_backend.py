import ssl

from django.core.mail.backends.smtp import EmailBackend as DjangoSMTPBackend


class InsecureTLSEmailBackend(DjangoSMTPBackend):
    """Identical to Django's stock SMTP backend except it does not verify the
    mail server's TLS certificate identity.

    mail.probulkmailer.com currently presents a self-signed certificate,
    which Python correctly refuses to trust by default (SSLCertVerificationError).
    This is a deliberate, temporary compromise the user explicitly chose
    (2026-07-15) to get real email delivery working before the provider
    issues a properly CA-signed certificate — connections still use STARTTLS
    (encrypted in transit), just without verifying the server is who it
    claims to be, so this is vulnerable to an active MITM on the network
    path, not passive sniffing. The 4 mailbox passwords are exchanged over
    this connection during SMTP AUTH.

    Revert the moment a real certificate exists: change EMAIL_BACKEND back to
    'django.core.mail.backends.smtp.EmailBackend' in settings.py (one line).
    """

    @property
    def ssl_context(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context
