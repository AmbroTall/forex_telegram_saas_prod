from datetime import timedelta

from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone


@receiver(post_save, sender=User)
def ensure_superuser_has_vip_subscription(sender, instance, **kwargs):
    """Self-healing: is_vip_user() already grants staff full access via a
    bypass, but several templates (my_subscription.html, admin dashboards,
    future ones) check subscription.plan directly rather than going through
    that single source of truth — so a superuser whose actual Subscription
    row still says 'free' looks inconsistent (e.g. saw "Upgrade to VIP" on
    their own account, and got swept into the free-tier promo campaign
    before that was special-cased). Keeps the DB record itself accurate
    instead of relying on every call site remembering the bypass."""
    if not instance.is_superuser:
        return
    from .models import Subscription
    sub, _ = Subscription.objects.get_or_create(user=instance)
    if sub.plan != 'vip' or not sub.is_active:
        sub.plan = 'vip'
        sub.is_active = True
        # Effectively perpetual rather than NULL — sidesteps any lookup
        # (e.g. expires_at__lt=now()) that might not treat NULL as
        # "not expired" consistently across the codebase.
        sub.expires_at = timezone.now() + timedelta(days=365 * 100)
        sub.save(update_fields=['plan', 'is_active', 'expires_at'])
