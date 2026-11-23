from rest_framework.routers import DefaultRouter

from apps.gallery import views

router = DefaultRouter()
router.register('albums', views.AlbumViewSet, basename='album')
router.register('items', views.GalleryItemViewSet, basename='gallery-item')

urlpatterns = router.urls
