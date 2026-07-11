from django.urls import path
from . import views

urlpatterns = [
    path('', views.signal_list, name='signal_list'),
    path('<int:pk>/', views.signal_detail, name='signal_detail'),
    path('history/', views.signal_history, name='signal_history'),
]
