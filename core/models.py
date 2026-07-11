from django.db import models

class SiteStats(models.Model):
    label = models.CharField(max_length=50, default='main')
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name = 'Site Statistics'
    def __str__(self):
        return f"Stats (updated {self.updated_at})"
