"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.views import TokenRefreshView

from config import settings

urlpatterns = [
    path('django-admin/', admin.site.urls),

    # API
    path('api/', include('apps.core.urls')),
    path('api/', include('apps.users.urls')),
    path('api/schedule/', include('apps.schedule.urls')),
    path('api/gallery/', include('apps.gallery.urls')),
    path('api/news/', include('apps.news.urls')),
    path('api/feasts/', include('apps.feasts.urls')),
    path('api/clergy/', include('apps.clergy.urls')),
    path('api/contacts/', include('apps.contacts.urls')),
    path('api/auth/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
]

# В dev медиа отдаёт Django: в docker это делает nginx, но прямой доступ
# к :8000 и dev-сервер фронтенда (quasar dev) должны видеть те же файлы.
if settings.DEBUG and settings.GALLERY_STORAGE != 's3':
    from django.conf.urls.static import static

    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
