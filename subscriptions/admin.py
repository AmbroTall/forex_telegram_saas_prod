from django.contrib import admin
from .models import Subscription, PaymentRecord

@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ['user', 'plan', 'is_active', 'started_at', 'expires_at']
    list_filter = ['plan', 'is_active']
    actions = ['activate_vip']

    def activate_vip(self, request, queryset):
        from django.utils import timezone
        from datetime import timedelta
        for sub in queryset:
            sub.plan = 'vip'
            sub.is_active = True
            sub.expires_at = timezone.now() + timedelta(days=30)
            sub.save()
        self.message_user(request, f"{queryset.count()} subscriptions activated as VIP.")
    activate_vip.short_description = "Activate VIP (30 days)"

@admin.register(PaymentRecord)
class PaymentRecordAdmin(admin.ModelAdmin):
    list_display = ['user', 'amount', 'plan', 'mpesa_code', 'status', 'created_at']
    list_filter = ['status', 'plan']
