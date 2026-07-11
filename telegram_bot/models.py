from django.db import models

class TelegramLog(models.Model):
    signal_pair = models.CharField(max_length=20)
    message = models.TextField()
    channel = models.CharField(max_length=50)
    sent_at = models.DateTimeField(auto_now_add=True)
    success = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.signal_pair} -> {self.channel} ({self.sent_at})"
