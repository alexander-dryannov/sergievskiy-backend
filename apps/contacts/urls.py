from django.urls import path

from apps.contacts import views

urlpatterns = [
    path('info/', views.ContactInfoView.as_view(), name='contact-info'),
]
