from rest_framework.routers import DefaultRouter

from apps.feasts import views

router = DefaultRouter()
router.register('', views.FeastViewSet, basename='feast')

urlpatterns = router.urls
