from rest_framework.routers import DefaultRouter

from apps.news import views

router = DefaultRouter()
router.register('posts', views.NewsPostViewSet, basename='newspost')
router.register('comments', views.CommentViewSet, basename='newscomment')

urlpatterns = router.urls
