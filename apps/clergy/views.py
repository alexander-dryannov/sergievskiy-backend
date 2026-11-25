from rest_framework import status, viewsets
from rest_framework.response import Response

from apps.clergy.models import ClergyMember
from apps.clergy.serializers import (
    ClergyMemberSerializer,
    ClergyMemberWriteSerializer,
)
from apps.clergy.tasks import delete_member_files
from apps.core.permissions import IsAdminOrReadOnly


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and user.is_admin)


class ClergyMemberViewSet(viewsets.ModelViewSet):
    """
    Духовенство.

    Чтение — всем (анонимам только опубликованные), запись — администраторам.
    Список отдаёт полные профили без пагинации: карточек немного, а фронт
    за счёт этого переключает священнослужителей мгновенно, без запросов.
    """

    permission_classes = [IsAdminOrReadOnly]
    queryset = (
        ClergyMember.objects
        .prefetch_related('member_roles', 'education_entries', 'award_entries')
    )
    pagination_class = None

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ClergyMemberWriteSerializer
        return ClergyMemberSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if not is_admin(self.request.user):
            queryset = queryset.filter(is_published=True)
        return queryset

    def _profile_response(self, member: ClergyMember, status_code=None):
        """Полный профиль в ответе: фронт обновляет список без перезагрузки."""
        refreshed = self.get_queryset().get(pk=member.pk)
        serializer = ClergyMemberSerializer(
            refreshed, context=self.get_serializer_context()
        )
        return Response(serializer.data, status=status_code)

    def create(self, request, *args, **kwargs):
        serializer = ClergyMemberWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = serializer.save()
        return self._profile_response(member, status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = ClergyMemberWriteSerializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        member = serializer.save()
        return self._profile_response(member)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        names = [
            instance.photo_original.name if instance.photo_original else '',
            instance.photo.name if instance.photo else '',
            instance.photo_avatar.name if instance.photo_avatar else '',
        ]
        instance.delete()
        if any(names):
            delete_member_files.delay([n for n in names if n])
        return Response(status=status.HTTP_204_NO_CONTENT)
