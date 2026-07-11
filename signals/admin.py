from django.contrib import admin
from .models import Signal, SourceTrader, SourcePlatform

@admin.register(Signal)
class SignalAdmin(admin.ModelAdmin):
    list_display = ['pair', 'direction', 'entry_price', 'status', 'result', 'pips_gained', 'tier', 'opened_at']
    list_filter = ['status', 'result', 'tier', 'direction']
    search_fields = ['pair']

@admin.register(SourceTrader)
class SourceTraderAdmin(admin.ModelAdmin):
    list_display = ['display_name', 'platform', 'win_rate', 'total_signals', 'total_pips']

@admin.register(SourcePlatform)
class SourcePlatformAdmin(admin.ModelAdmin):
    list_display = ['name', 'url', 'is_active']
