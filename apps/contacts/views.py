from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.contacts.models import ContactInfo
from apps.contacts.serializers import (
    ContactInfoSerializer,
    ContactInfoWriteSerializer,
)
from apps.core.permissions import IsAdminOrReadOnly


def get_contact_info(create: bool = False) -> ContactInfo | None:
    """Singleton: одна запись контактов, создаётся при первой правке."""
    instance = ContactInfo.objects.first()
    if instance is None and create:
        instance = ContactInfo.objects.create()
    return instance


class ContactInfoView(APIView):
    """
    Контакты храма — одна запись.

    GET — всем, PUT/PATCH — администраторам.
    """

    permission_classes = [IsAdminOrReadOnly]

    def get(self, request):
        instance = get_contact_info()
        if instance is None:
            return Response({
                'address': '',
                'map_provider': '',
                'yandex_map_iframe': '',
                'map_lat': None,
                'map_lng': None,
                'map_zoom': 16,
                'phones': [],
                'emails': [],
            })
        serializer = ContactInfoSerializer(instance)
        return Response(serializer.data)

    def put(self, request):
        return self._update(request, partial=False)

    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial: bool):
        instance = get_contact_info(create=True)
        serializer = ContactInfoWriteSerializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(
            ContactInfoSerializer(instance).data,
            status=status.HTTP_200_OK,
        )
