from django.urls import path
from . import views

urlpatterns = [
    path('plans/', views.plans, name='plans'),
    path('checkout/<str:plan>/', views.checkout, name='checkout'),
    path('paystack/callback/', views.paystack_callback, name='paystack_callback'),
    path('paystack/webhook/', views.paystack_webhook, name='paystack_webhook'),
    path('my-subscription/', views.my_subscription, name='my_subscription'),
    path('vip-invite/', views.vip_invite, name='vip_invite'),
]
