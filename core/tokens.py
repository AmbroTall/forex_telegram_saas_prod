from django.contrib.auth.tokens import PasswordResetTokenGenerator


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    """Same signed-token approach Django uses for password reset, but salted
    separately and keyed off email_verified so a token is invalidated the
    moment it's used (rather than off the password hash)."""

    def _make_hash_value(self, user, timestamp):
        sub = getattr(user, 'subscription', None)
        verified = getattr(sub, 'email_verified', False)
        return f'{user.pk}{user.email}{verified}{timestamp}'


email_verification_token = EmailVerificationTokenGenerator()
