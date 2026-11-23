from django.conf import settings
from django.db import transaction
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.core.permissions import IsAdminOrReadOnly
from apps.gallery.models import Album, GalleryItem
from apps.gallery.serializers import (
    AlbumDetailSerializer,
    AlbumListSerializer,
    AlbumWriteSerializer,
    GalleryItemSerializer,
    GalleryItemWriteSerializer,
    GalleryStatusSerializer,
    GalleryUploadSerializer,
)
from apps.gallery.tasks import delete_item_files, process_item, reprocess_image


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and user.is_admin)


def _file_names(item: GalleryItem) -> list[str]:
    """Все файлы записи, которые надо удалить из хранилища."""
    names = [
        item.original.name if item.original else '',
        item.image.name if item.image else '',
        item.thumbnail.name if item.thumbnail else '',
        item.poster.name if item.poster else '',
        item.video_source.name if item.video_source else '',
        item.hls_manifest,
    ]
    return [name for name in names if name]


class AlbumViewSet(viewsets.ModelViewSet):
    """
    Альбомы галереи и их содержимое.

    Чтение — всем (анонимам и обычным пользователям только опубликованные),
    создание, правка, удаление и загрузка файлов — администраторам.
    """

    permission_classes = [IsAdminOrReadOnly]
    queryset = Album.objects.prefetch_related('items', 'cover').all()
    # Альбомов на приходе немного, фронтенду нужен весь список для сетки.
    pagination_class = None

    def get_serializer_class(self):
        if self.action == 'list':
            return AlbumListSerializer
        if self.action in ('create', 'update', 'partial_update'):
            return AlbumWriteSerializer
        return AlbumDetailSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if not is_admin(self.request.user):
            queryset = queryset.filter(is_published=True)
        return queryset

    def _detail(self, album: Album) -> Response:
        album.refresh_from_db()
        return Response(
            AlbumDetailSerializer(album, context=self.get_serializer_context()).data
        )

    def create(self, request, *args, **kwargs):
        serializer = AlbumWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        album = serializer.save(created_by=request.user)
        return self._detail(album)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = AlbumWriteSerializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return self._detail(instance)

    def destroy(self, request, *args, **kwargs):
        """Файлы альбома чистим в хранилище, иначе они останутся сиротами."""
        instance = self.get_object()
        names: list[str] = []
        prefixes: list[str] = []
        for item in instance.items.all():
            names.extend(_file_names(item))
            if item.hls_prefix:
                prefixes.append(item.hls_prefix)
        album_id = instance.pk

        instance.delete()

        if names:
            delete_item_files.delay(album_id, 0, names, '')
        for prefix in prefixes:
            delete_item_files.delay(album_id, 0, [], prefix)

        return Response(status=status.HTTP_204_NO_CONTENT)

    # --- Загрузка файлов ---

    @action(
        detail=True,
        methods=['post'],
        url_path='upload',
        parser_classes=[MultiPartParser, FormParser],
    )
    def upload(self, request, pk=None):
        """
        Приём одного файла в альбом.

        Файлы отправляются по одному: фронтенд показывает прогресс каждой
        загрузки отдельно, и ошибка одного файла не останавливает очередь.
        """
        album = self.get_object()

        serializer = GalleryUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        file = serializer.validated_data['file']
        kind = getattr(file, '_gallery_kind', GalleryItem.Kind.IMAGE)

        item = GalleryItem.objects.create(
            album=album,
            kind=kind,
            original=file,
            original_name=file.name,
            caption=serializer.validated_data.get('caption', ''),
            rotation=serializer.validated_data.get('rotation', 0),
            ordering=album.items.count(),
        )

        # Задачу ставим после коммита, чтобы воркер гарантированно увидел запись.
        transaction.on_commit(lambda: process_item.delay(item.pk))

        return Response(
            GalleryItemSerializer(item).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='reprocess')
    def reprocess(self, request, pk=None):
        """Повторно поставить в очередь необработанные или ошибочные файлы."""
        album = self.get_object()
        ids = list(
            album.items.filter(
                status__in=[GalleryItem.Status.PENDING, GalleryItem.Status.ERROR]
            ).values_list('id', flat=True)
        )
        for item_id in ids:
            process_item.delay(item_id)
        return Response({'queued': ids})

    @action(detail=True, methods=['post'], url_path='reorder')
    def reorder(self, request, pk=None):
        """Упорядочивает файлы альбома по списку id из фронтенда."""
        album = self.get_object()
        ids = request.data.get('ids')
        if not isinstance(ids, list):
            return Response(
                {'ids': ['Ожидается список идентификаторов файлов.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        positions = {int(item_id): index for index, item_id in enumerate(ids)}
        items = list(album.items.filter(id__in=positions))
        for item in items:
            item.ordering = positions[item.id]
        GalleryItem.objects.bulk_update(items, ['ordering'])

        return self._detail(album)

    # --- Справочники ---

    @action(detail=False, methods=['get'], url_path='kinds')
    def kinds(self, request):
        """Типы файлов галереи для подписей и фильтров на фронте."""
        payload = [
            {'value': value, 'label': label}
            for value, label in GalleryItem.Kind.choices
        ]
        return Response(payload)

    @action(detail=False, methods=['get'], url_path='limits')
    def limits(self, request):
        """Лимиты загрузки для интерфейса предпросмотра файлов."""
        return Response({
            'max_upload_mb': getattr(settings, 'GALLERY_MAX_UPLOAD_MB', 200),
            'image_extensions': list(GalleryUploadSerializer.IMAGE_EXTENSIONS),
            'video_extensions': list(GalleryUploadSerializer.VIDEO_EXTENSIONS),
        })


class GalleryItemViewSet(
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Файл галереи: правка подписи, порядка и поворота, удаление."""

    permission_classes = [IsAdminOrReadOnly]
    queryset = GalleryItem.objects.select_related('album').all()

    def get_object(self):
        instance = super().get_object()
        # Файлы неопубликованного альбома видны только администраторам.
        if not instance.album.is_published and not is_admin(self.request.user):
            self.permission_denied(request=self.request)
        return instance

    def get_serializer_class(self):
        if self.action in ('update', 'partial_update'):
            return GalleryItemWriteSerializer
        return GalleryItemSerializer

    def update(self, request, *args, **kwargs):
        """
        При изменении угла поворота изображения варианты перерабатываются в
        фоне — сетка не должна показывать старый кадр.
        """
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = GalleryItemWriteSerializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)

        new_rotation = serializer.validated_data.get('rotation')
        rotation_changed = (
            new_rotation is not None
            and instance.kind == GalleryItem.Kind.IMAGE
            and new_rotation != instance.rotation
        )
        serializer.save()

        if rotation_changed:
            reprocess_image.delay(instance.pk, new_rotation)

        return Response(GalleryItemSerializer(instance).data)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        names = _file_names(instance)
        prefix = instance.hls_prefix
        item_id = instance.pk
        album_id = instance.album_id

        instance.delete()

        delete_item_files.delay(album_id, item_id, names, prefix)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['get'], url_path='status')
    def status_by_ids(self, request):
        """
        Опрос состояния обработки: ?ids=1,2,3.

        Виджет загрузок следит не только за отправкой файла, но и за тем,
        когда сервер закончил конвертацию и файл стал виден в галерее.
        """
        raw = request.query_params.get('ids', '')
        ids = [part for part in raw.split(',') if part.strip().isdigit()]
        queryset = GalleryItem.objects.filter(id__in=ids)
        if not is_admin(request.user):
            queryset = queryset.filter(album__is_published=True)
        return Response(GalleryStatusSerializer(queryset, many=True).data)
