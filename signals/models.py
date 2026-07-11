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
    url = models.URLField(blank=True)
    logo = models.ImageField(upload_to='platforms/', blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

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
    stop_loss = models.DecimalField(max_digits=12, decimal_places=5)
    take_profit_1 = models.DecimalField(max_digits=12, decimal_places=5)
    take_profit_2 = models.DecimalField(max_digits=12, decimal_places=5, null=True, blank=True)
    take_profit_3 = models.DecimalField(max_digits=12, decimal_places=5, null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='open')
    result = models.CharField(max_length=10, choices=RESULT_CHOICES, default='pending')
    pips_gained = models.IntegerField(default=0)
    tier = models.CharField(max_length=4, choices=TIER_CHOICES, default='free')
    analysis = models.TextField(blank=True)
    chart_image = models.ImageField(upload_to='charts/', blank=True)
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    telegram_sent = models.BooleanField(default=False)
    external_id = models.CharField(max_length=100, blank=True, db_index=True)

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
        try:
            risk = abs(float(self.entry_price) - float(self.stop_loss))
            reward = abs(float(self.take_profit_1) - float(self.entry_price))
            if risk == 0:
                return 0
            return round(reward / risk, 1)
        except:
            return 0
