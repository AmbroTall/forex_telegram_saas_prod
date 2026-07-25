import secrets

from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


def _generate_referral_code():
    # 8 chars of base32-ish alphabet, no 0/O/1/I confusion, short enough to
    # type/read but with enough entropy that guessing another user's isn't
    # practical (not that it would matter much — worst case someone claims a
    # referral that isn't theirs, which only matters once the referred user
    # actually pays, and payout is manually verified anyway).
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(8))


class Subscription(models.Model):
    PLAN_CHOICES = [('free', 'Free'), ('vip', 'VIP')]
    STATUS_CHOICES = [('active', 'Active'), ('expired', 'Expired'), ('cancelled', 'Cancelled')]

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    plan = models.CharField(max_length=10, choices=PLAN_CHOICES, default='free')
    is_active = models.BooleanField(default=True)
    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    telegram_username = models.CharField(max_length=100, blank=True)
    mpesa_number = models.CharField(max_length=20, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    phone_verified = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    # Opts out of the marketing stream only (promo nudges, renewal reminders)
    # — never applied to transactional mail (verification, password reset,
    # receipts), which isn't legally required to offer an unsubscribe.
    marketing_opt_out = models.BooleanField(default=False)
    # Set at registration when the user ticks the Terms/Privacy checkbox —
    # null for accounts created before this field existed (e.g. via Telegram,
    # see telegram_bot.inbound._get_or_create_user) or before this requirement
    # was added, so absence isn't itself proof of never having agreed.
    agreed_to_terms_at = models.DateTimeField(null=True, blank=True)
    last_promo_sent_at = models.DateTimeField(null=True, blank=True)
    last_renewal_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    # Tracks the win-back/FOMO drip (core.tasks.send_promo_campaign_task): up
    # to 3 emails a few days apart right after promo_sequence_started_at
    # (set at registration, and reset whenever a lapsed VIP gets downgraded
    # back to free), then a standing monthly cadence after that.
    promo_sequence_count = models.PositiveIntegerField(default=0)
    promo_sequence_started_at = models.DateTimeField(null=True, blank=True)
    referral_code = models.CharField(max_length=12, unique=True, default=_generate_referral_code)

    def __str__(self):
        return f"{self.user.username} - {self.plan}"

    @property
    def is_expired(self):
        if self.expires_at and timezone.now() > self.expires_at:
            return True
        return False

    @property
    def days_remaining(self):
        if not self.expires_at:
            return None
        delta = self.expires_at - timezone.now()
        return max(0, delta.days)

class PaymentRecord(models.Model):
    STATUS_CHOICES = [('pending', 'Pending'), ('confirmed', 'Confirmed'), ('failed', 'Failed')]
    GATEWAY_CHOICES = [('paystack', 'Paystack'), ('mpesa', 'M-Pesa (manual, legacy)')]

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=5, default='USD')
    plan = models.CharField(max_length=10)
    months = models.IntegerField(default=1)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    gateway = models.CharField(max_length=10, choices=GATEWAY_CHOICES, default='paystack')
    reference = models.CharField(max_length=100, blank=True, unique=True, null=True)
    # Set only when this payment was started from the Telegram bot (rather than
    # the website) so the confirmation poller knows where to send the
    # "you're VIP now" notification once Paystack confirms the payment.
    telegram_chat_id = models.CharField(max_length=50, blank=True)
    mpesa_code = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.username} - {self.currency} {self.amount} - {self.status}"


class Referral(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending (not paid yet)'),
        ('eligible', 'Eligible for payout'),
        ('paid', 'Paid'),
    ]

    referrer = models.ForeignKey(User, related_name='referrals_made', on_delete=models.CASCADE)
    # OneToOne: a user can only ever be the referred party once, ever — the
    # simplest guard against someone re-registering to farm repeat rewards
    # for the same referrer (a new User row is a new referral candidate
    # regardless, but at least one real person can't trigger this twice).
    referred_user = models.OneToOneField(User, related_name='referred_by', on_delete=models.CASCADE)
    code_used = models.CharField(max_length=12)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    reward_amount_kes = models.DecimalField(max_digits=10, decimal_places=2, default=100)
    triggering_payment = models.ForeignKey(PaymentRecord, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    eligible_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    payout_note = models.CharField(max_length=200, blank=True, help_text='e.g. M-Pesa confirmation code sent to the referrer')

    def __str__(self):
        return f"{self.referrer.username} referred {self.referred_user.username} ({self.status})"
