from django.contrib import admin
from .models import TelegramLog

@admin.register(TelegramLog)
class TelegramLogAdmin(admin.ModelAdmin):
    list_display = ['signal_pair', 'purpose', 'channel', 'success', 'sent_at']
    list_filter = ['purpose', 'success', 'channel']
