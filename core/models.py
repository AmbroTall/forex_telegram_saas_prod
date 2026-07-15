from django.db import models

class SiteStats(models.Model):
    label = models.CharField(max_length=50, default='main')
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name = 'Site Statistics'
    def __str__(self):
        return f"Stats (updated {self.updated_at})"

class ContactMessage(models.Model):
    """Persisted copy of every Contact-Us submission — send_contact_notification
    emails support@ but that's fire-and-forget, this is what the admin
    dashboard reads to show 'messages from clients'."""
    name = models.CharField(max_length=100)
    email = models.EmailField()
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} <{self.email}> — {self.created_at:%Y-%m-%d}"
