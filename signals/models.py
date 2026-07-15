from django.db import models
from django.utils import timezone

class ZuluTradeToken(models.Model):
    """Singleton row (pk=1) holding the latest ZuluTrade OAuth refresh token,
    so ZuluTradeClient can pick up wherever the last successful login left
    off instead of relying on a static value in .env."""
    refresh_token = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"ZuluTrade token (updated {self.updated_at:%Y-%m-%d %H:%M})"

class SourcePlatform(models.Model):
    name = models.CharField(max_length=100)
    # Overrides `name` wherever the platform is shown to end users (e.g. the
    # leaderboard) without touching `name` itself, which sync code matches on
    # via get_or_create(name=...) — renaming `name` directly would silently
    # create a duplicate row on the next sync. Set for platforms whose real
    # name we can't display publicly (e.g. ZuluTrade, for trademark reasons).
    public_label = models.CharField(max_length=100, blank=True)
    url = models.URLField(blank=True)
    logo = models.ImageField(upload_to='platforms/', blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    @property
    def display_name(self):
        return self.public_label or self.name

class SourceTrader(models.Model):
    platform = models.ForeignKey(SourcePlatform, on_delete=models.CASCADE)
    username = models.CharField(max_length=100)
    display_name = models.CharField(max_length=100)
    external_account_id = models.CharField(max_length=100, blank=True, db_index=True)
    win_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    total_signals = models.IntegerField(default=0)
    total_pips = models.IntegerField(default=0)
    monthly_pips = models.IntegerField(default=0)
    followers = models.IntegerField(default=0)
    avatar = models.ImageField(upload_to='traders/', blank=True)
    verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.display_name} ({self.platform})"

class Signal(models.Model):
    DIRECTION_CHOICES = [('buy', 'BUY'), ('sell', 'SELL')]
    STATUS_CHOICES = [('open', 'Open'), ('closed', 'Closed'), ('cancelled', 'Cancelled')]
    RESULT_CHOICES = [('win', 'Win'), ('loss', 'Loss'), ('breakeven', 'Breakeven'), ('pending', 'Pending')]
    TIER_CHOICES = [('free', 'Free'), ('vip', 'VIP')]

    source_trader = models.ForeignKey(SourceTrader, on_delete=models.CASCADE)
    pair = models.CharField(max_length=20)
    direction = models.CharField(max_length=4, choices=DIRECTION_CHOICES)
    entry_price = models.DecimalField(max_digits=12, decimal_places=5)
    stop_loss = models.DecimalField(max_digits=12, decimal_places=5, null=True, blank=True)
    take_profit_1 = models.DecimalField(max_digits=12, decimal_places=5, null=True, blank=True)
    take_profit_2 = models.DecimalField(max_digits=12, decimal_places=5, null=True, blank=True)
    take_profit_3 = models.DecimalField(max_digits=12, decimal_places=5, null=True, blank=True)
    sl_tp_estimated = models.BooleanField(
        default=False,
        help_text='Stop-loss/take-profit were not provided by the source and were '
                   'calculated by FX Pulse, not set by the original trader.')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='open')
    result = models.CharField(max_length=10, choices=RESULT_CHOICES, default='pending')
    pips_gained = models.IntegerField(default=0)
    tier = models.CharField(max_length=4, choices=TIER_CHOICES, default='free')
    analysis = models.TextField(blank=True)
    chart_image = models.ImageField(upload_to='charts/', blank=True)
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    telegram_sent = models.BooleanField(default=False)
    public_win_posted = models.BooleanField(
        default=False,
        help_text='Whether this win has already been amplified to the public '
                   'Telegram channel — prevents re-posting on repeated syncs.')
    public_teaser_posted = models.BooleanField(
        default=False,
        help_text='Whether a locked teaser for this signal has already been '
                   'posted to the public Telegram channel.')
    external_id = models.CharField(max_length=100, blank=True, db_index=True)
    # Unrealized P&L on a still-open trade, refreshed every sync cycle from
    # ZuluTrade's floatingPips/floatingPnl fields. Only meaningful while
    # status='open' — left stale (not cleared) once a trade closes, since
    # pips_gained/result take over as the source of truth at that point.
    floating_pips = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    floating_pnl = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    floating_updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-opened_at']
        constraints = [
            models.UniqueConstraint(
                fields=['source_trader', 'external_id'],
                condition=~models.Q(external_id=''),
                name='unique_external_signal_per_trader',
            )
        ]

    def __str__(self):
        return f"{self.pair} {self.direction.upper()} - {self.status}"

    @property
    def risk_reward(self):
        if self.stop_loss is None or self.take_profit_1 is None:
            return None
        try:
            risk = abs(float(self.entry_price) - float(self.stop_loss))
            reward = abs(float(self.take_profit_1) - float(self.entry_price))
            if risk == 0:
                return 0
            return round(reward / risk, 1)
        except:
            return 0
