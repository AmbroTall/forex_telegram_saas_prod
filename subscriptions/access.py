from django.utils import timezone

from .models import Subscription


def is_vip_user(user):
    """Single source of truth for free/VIP gating, used by dashboard and
    signal views. Staff/superusers always see VIP content (matches their
    Django admin access). A Subscription only counts while is_active, plan
    is 'vip', and it hasn't passed expires_at — activate_vip never flips
    is_active back off on expiry, so expiry must be checked here too."""
    if not user.is_authenticated:
        return False
    if user.is_staff:
        return True
    return Subscription.objects.filter(user=user, plan='vip', is_active=True).exclude(
        expires_at__lt=timezone.now()
    ).exists()


def get_subscription(user):
    if not user.is_authenticated:
        return None
    return Subscription.objects.filter(user=user).first()
