from django.urls import path
from . import views

urlpatterns = [
    path('plans/', views.plans, name='plans'),
    path('checkout/<str:plan>/', views.checkout, name='checkout'),
    path('confirm/', views.confirm_payment, name='confirm_payment'),
    path('my-subscription/', views.my_subscription, name='my_subscription'),
]
