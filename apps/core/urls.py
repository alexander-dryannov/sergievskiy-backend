from django.urls import path

from apps.core import views

urlpatterns = [
    path('settings/', views.SiteSettingsView.as_view(), name='site-settings'),
]
