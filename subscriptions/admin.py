from django.contrib import admin
from .models import Subscription, PaymentRecord, Referral

@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ['user', 'plan', 'is_active', 'started_at', 'expires_at', 'referral_code']
    list_filter = ['plan', 'is_active']
    search_fields = ['user__username', 'user__email', 'referral_code']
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

@admin.register(Referral)
class ReferralAdmin(admin.ModelAdmin):
    list_display = ['referrer', 'referred_user', 'status', 'reward_amount_kes', 'created_at', 'eligible_at', 'paid_at']
    list_filter = ['status']
    search_fields = ['referrer__username', 'referred_user__username']
    actions = ['mark_paid']

    def mark_paid(self, request, queryset):
        from django.utils import timezone
        eligible = queryset.filter(status='eligible')
        skipped = queryset.exclude(status='eligible').count()
        eligible.update(status='paid', paid_at=timezone.now())
        msg = f"{eligible.count()} referral(s) marked paid."
        if skipped:
            msg += f" Skipped {skipped} not in 'eligible' status."
        self.message_user(request, msg)
    mark_paid.short_description = "Mark selected as paid (after sending M-Pesa manually)"
