from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import SiteSettings
from apps.core.permissions import IsAdminOrReadOnly
from apps.core.serializers import (
    SiteSettingsSerializer,
    SiteSettingsWriteSerializer,
)


def get_site_settings(create: bool = False) -> SiteSettings | None:
    """Singleton: одна запись настроек, создаётся при первой правке."""
    instance = SiteSettings.objects.first()
    if instance is None and create:
        instance = SiteSettings.objects.create()
    return instance


class SiteSettingsView(APIView):
    """
    Настройки сайта — одна запись.

    GET — всем, PUT/PATCH — администраторам.
    """

    permission_classes = [IsAdminOrReadOnly]

    def get(self, request):
        instance = get_site_settings()
        if instance is None:
            instance = SiteSettings.objects.create()
        serializer = SiteSettingsSerializer(instance)
        return Response(serializer.data)

    def put(self, request):
        return self._update(request, partial=False)

    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial: bool):
        instance = get_site_settings(create=True)
        serializer = SiteSettingsWriteSerializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(
            SiteSettingsSerializer(instance).data,
            status=status.HTTP_200_OK,
        )
