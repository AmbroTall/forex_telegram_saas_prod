from django.db import models

class TelegramLog(models.Model):
    PURPOSE_CHOICES = [
        ('signal', 'Signal Alert'),
        ('teaser', 'Public Teaser'),
        ('win_amplify', 'Win Amplification'),
        ('fomo', 'FOMO Promo'),
    ]
    signal_pair = models.CharField(max_length=20, blank=True)
    message = models.TextField()
    channel = models.CharField(max_length=50)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES, default='signal')
    sent_at = models.DateTimeField(auto_now_add=True)
    success = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.signal_pair} -> {self.channel} ({self.sent_at})"


class TelegramUpdateOffset(models.Model):
    """Singleton row (pk=1) holding the last processed Telegram update_id, so
    the polling task (no public webhook available yet) doesn't reprocess or
    skip messages across separate Celery task runs."""
    last_update_id = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
