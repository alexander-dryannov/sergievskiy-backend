from django.conf import settings
from rest_framework import serializers

from apps.gallery.models import Album, GalleryItem
from apps.gallery.storage import storage_url


class GalleryItemSerializer(serializers.ModelSerializer):
    """Публичное представление файла: только готовые к показ варианты."""

    kind_display = serializers.CharField(source='get_kind_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    thumbnail_url = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    poster_url = serializers.SerializerMethodField()
    hls_url = serializers.SerializerMethodField()
    video_url = serializers.SerializerMethodField()
    preview_url = serializers.SerializerMethodField()

    class Meta:
        model = GalleryItem
        fields = [
            'id', 'album', 'kind', 'kind_display', 'status', 'status_display',
            'original_name', 'caption', 'ordering',
            'width', 'height', 'aspect_ratio', 'duration', 'rotation',
            'thumbnail_url', 'image_url', 'poster_url', 'hls_url', 'video_url',
            'preview_url', 'error_message', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'album', 'kind', 'status', 'original_name', 'width', 'height',
            'duration', 'error_message', 'created_at', 'updated_at',
        ]

    def get_thumbnail_url(self, obj: GalleryItem) -> str:
        return storage_url(obj.thumbnail.name) if obj.thumbnail else ''

    def get_image_url(self, obj: GalleryItem) -> str:
        return storage_url(obj.image.name) if obj.image else ''

    def get_poster_url(self, obj: GalleryItem) -> str:
        return storage_url(obj.poster.name) if obj.poster else ''

    def get_hls_url(self, obj: GalleryItem) -> str:
        return storage_url(obj.hls_manifest) if obj.hls_manifest else ''

    def get_video_url(self, obj: GalleryItem) -> str:
        return storage_url(obj.video_source.name) if obj.video_source else ''

    def get_preview_url(self, obj: GalleryItem) -> str:
        """Картинка для плитки сетки: миниатюра, постер или обложка видео."""
        for file in (obj.thumbnail, obj.poster, obj.image):
            if file:
                return storage_url(file.name)
        return ''


class GalleryItemWriteSerializer(serializers.ModelSerializer):
    """Правка файла: подпись, порядок, поворот изображения."""

    class Meta:
        model = GalleryItem
        fields = ['id', 'caption', 'ordering', 'rotation']
        read_only_fields = ['id']

    def validate_rotation(self, value: int) -> int:
        if value not in (0, 90, 180, 270):
            raise serializers.ValidationError(
                'Допустимы повороты 0, 90, 180 или 270 градусов.'
            )
        return value


class AlbumListSerializer(serializers.ModelSerializer):
    """Плитка альбома в сетке: обложка-миниатюра и количество файлов."""

    cover_url = serializers.SerializerMethodField()
    cover_ratio = serializers.SerializerMethodField()
    items_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Album
        fields = [
            'id', 'title', 'slug', 'description', 'is_published', 'ordering',
            'cover_url', 'cover_ratio', 'items_count', 'created_at', 'updated_at',
        ]

    def get_cover_url(self, obj: Album) -> str:
        cover = obj.effective_cover
        if cover is None:
            return ''
        for file in (cover.thumbnail, cover.poster, cover.image):
            if file:
                return storage_url(file.name)
        return ''

    def get_cover_ratio(self, obj: Album) -> float | None:
        cover = obj.effective_cover
        return cover.aspect_ratio if cover else None


class AlbumDetailSerializer(AlbumListSerializer):
    cover = serializers.PrimaryKeyRelatedField(
        queryset=GalleryItem.objects.all(),
        required=False,
        allow_null=True,
    )
    items = serializers.SerializerMethodField()

    class Meta(AlbumListSerializer.Meta):
        fields = AlbumListSerializer.Meta.fields + [
            'cover', 'items', 'created_by',
        ]

    def get_items(self, obj: Album) -> list[dict]:
        """
        Обычным пользователям и анонимам показываются только готовые файлы,
        администраторам — все, чтобы видеть прогресс обработки.
        """
        request = self.context.get('request')
        is_admin = bool(
            request
            and request.user.is_authenticated
            and getattr(request.user, 'is_admin', False)
        )
        queryset = obj.items.all()
        if not is_admin:
            queryset = queryset.filter(status=GalleryItem.Status.READY)
        return GalleryItemSerializer(queryset, many=True).data


class AlbumWriteSerializer(serializers.ModelSerializer):
    """Создание и правка альбома."""

    class Meta:
        model = Album
        fields = [
            'id', 'title', 'slug', 'description',
            'cover', 'is_published', 'ordering',
        ]
        read_only_fields = ['id', 'slug']

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите название альбома.')
        return value


class GalleryUploadSerializer(serializers.Serializer):
    """
    Форма загрузки одного файла.

    Файлы принимаются по одному: так фронтент может показывать прогресс
    каждого файла отдельно и не терять очередь при ошибке одной загрузки.
    """

    file = serializers.FileField(required=True)
    caption = serializers.CharField(required=False, allow_blank=True, max_length=250)
    rotation = serializers.IntegerField(required=False, default=0)

    IMAGE_EXTENSIONS = ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'tif', 'tiff', 'avif')
    VIDEO_EXTENSIONS = ('mp4', 'm4v', 'mov', 'webm', 'mkv', 'avi', 'mts')

    def validate_file(self, value):
        extension = value.name.rsplit('.', 1)[-1].lower() if '.' in value.name else ''

        if extension in self.IMAGE_EXTENSIONS:
            kind = GalleryItem.Kind.IMAGE
        elif extension in self.VIDEO_EXTENSIONS:
            kind = GalleryItem.Kind.VIDEO
        else:
            raise serializers.ValidationError(
                f'Файл «{value.name}» не поддерживается: '
                'загрузите изображение или видео.'
            )

        limit_mb = getattr(settings, 'GALLERY_MAX_UPLOAD_MB', 200)
        if value.size > limit_mb * 1024 * 1024:
            raise serializers.ValidationError(
                f'Файл «{value.name}» слишком большой: максимум {limit_mb} МБ.'
            )

        value._gallery_kind = kind
        return value


class GalleryStatusSerializer(serializers.ModelSerializer):
    """Минимальный ответ для опроса состояния обработки."""

    class Meta:
        model = GalleryItem
        fields = ['id', 'status', 'error_message']
