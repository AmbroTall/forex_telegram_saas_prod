from django.conf import settings
from django.template.loader import render_to_string
from django.core.mail import EmailMultiAlternatives
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .tokens import email_verification_token


def _send(subject, template_base, context, to_email):
    html_body = render_to_string(f'emails/{template_base}.html', context)
    text_body = render_to_string(f'emails/{template_base}.txt', context)
    msg = EmailMultiAlternatives(subject, text_body, settings.DEFAULT_FROM_EMAIL, [to_email])
    msg.attach_alternative(html_body, 'text/html')
    msg.send(fail_silently=True)


def send_welcome_email(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    verify_path = f'/verify-email/{uid}/{token}/'
    verify_url = f'{request.scheme}://{request.get_host()}{verify_path}'
    _send(
        subject='Welcome to FX Pulse — confirm your email',
        template_base='welcome',
        context={'user': user, 'verify_url': verify_url},
        to_email=user.email,
    )
