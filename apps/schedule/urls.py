from rest_framework.routers import DefaultRouter

from apps.schedule import views

router = DefaultRouter()
router.register('weeks', views.WeekViewSet, basename='week')
router.register('days', views.DayViewSet, basename='day')
router.register('services', views.ServiceViewSet, basename='service')

urlpatterns = router.urls
