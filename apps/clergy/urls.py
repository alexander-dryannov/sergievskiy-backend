from rest_framework.routers import DefaultRouter

from apps.clergy import views

router = DefaultRouter()
router.register('members', views.ClergyMemberViewSet, basename='clergymember')

urlpatterns = router.urls
