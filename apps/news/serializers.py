from django.conf import settings
from rest_framework import serializers

from apps.news.models import NewsComment, NewsPost
from apps.news.profanity import contains_profanity
from apps.news.sanitize import sanitize_html
from apps.gallery.storage import storage_url


class NewsAuthorSerializer(serializers.Serializer):
    """Публичная «визитка» автора комментария."""

    id = serializers.IntegerField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()


class NewsListSerializer(serializers.ModelSerializer):
    """Карточка ленты: обложка, заголовок, дата, аннотация, счётчик."""

    cover_url = serializers.SerializerMethodField()
    comments_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = NewsPost
        fields = [
            'id', 'title', 'lead', 'cover_url', 'published_at', 'created_at',
            'is_pinned', 'allow_comments', 'comments_count',
            # Флаги нужны админ-ленте; для публики безвредны.
            'is_published', 'cover_status',
        ]

    def get_cover_url(self, obj: NewsPost) -> str:
        # Для ленты хватит миниатюры: тот же кроп 16:9, но легче вес.
        if obj.cover_thumb:
            return storage_url(obj.cover_thumb.name)
        if obj.cover:
            return storage_url(obj.cover.name)
        return ''


class NewsDetailSerializer(NewsListSerializer):
    """Страница новости: полный текст и большая обложка."""

    body = serializers.SerializerMethodField()
    cover_full_url = serializers.SerializerMethodField()

    class Meta(NewsListSerializer.Meta):
        fields = NewsListSerializer.Meta.fields + ['body', 'cover_full_url']

    def get_body(self, obj: NewsPost) -> str:
        return obj.body

    def get_cover_full_url(self, obj: NewsPost) -> str:
        return storage_url(obj.cover.name) if obj.cover else ''


class NewsWriteSerializer(serializers.ModelSerializer):
    """Создание/правка публикации администратором."""

    cover = serializers.FileField(write_only=True, required=False, allow_null=True)
    # Отдельный флаг: в multipart нельзя передать «null» для FileField,
    # а обложку нужно уметь и удалять.
    remove_cover = serializers.BooleanField(
        write_only=True, required=False, default=False
    )

    class Meta:
        model = NewsPost
        fields = [
            'id', 'title', 'lead', 'body', 'cover', 'remove_cover',
            'is_published', 'is_pinned', 'allow_comments',
        ]
        read_only_fields = ['id']

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите заголовок новости.')
        return value

    def validate_lead(self, value: str) -> str:
        return value.strip()

    def validate_body(self, value: str) -> str:
        # XSS-фильтр: в базу уходит только разрешённая разметка QEditor.
        return sanitize_html(value)

    def validate_cover(self, value):
        if value is None:
            return None
        allowed = ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'avif', 'tif', 'tiff')
        extension = value.name.rsplit('.', 1)[-1].lower() if '.' in value.name else ''
        if extension not in allowed:
            raise serializers.ValidationError(
                'Обложкой может быть изображение (JPG, PNG, WebP и т.п.).'
            )
        limit_mb = getattr(settings, 'NEWS_MAX_UPLOAD_MB', 10)
        if value.size > limit_mb * 1024 * 1024:
            raise serializers.ValidationError(
                f'Файл обложки больше {limit_mb} МБ.'
            )
        return value

    def _queue_processing(self, post: NewsPost) -> None:
        from django.db import transaction

        from apps.news.tasks import process_cover

        transaction.on_commit(lambda: process_cover.delay(post.pk))

    def create(self, validated_data) -> NewsPost:
        cover = validated_data.pop('cover', None)
        validated_data.pop('remove_cover', None)
        request = self.context.get('request')
        post = NewsPost(
            **validated_data,
            author=request.user if request and request.user.is_authenticated else None,
        )
        post.save()
        if cover:
            # Файл сохраняем после первого save: upload_to получает pk
            # и раскладывает обложки по каталогам новости, а не в /tmp.
            post.cover_original = cover
            post.cover_status = NewsPost.CoverStatus.PENDING
            post.save(update_fields=['cover_original', 'cover_status'])
            self._queue_processing(post)
        return post

    def update(self, instance: NewsPost, validated_data) -> NewsPost:
        cover = validated_data.pop('cover', None)
        remove_cover = validated_data.pop('remove_cover', False)

        for field, value in validated_data.items():
            setattr(instance, field, value)

        if cover:
            # Новая картинка: старый обработанный вариант удаляем,
            # оригинал ставим в очередь на конвертацию.
            for file in (instance.cover, instance.cover_thumb, instance.cover_original):
                if file:
                    file.delete(save=False)
            instance.cover_original = cover
            instance.cover_status = NewsPost.CoverStatus.PENDING
        elif remove_cover:
            for file in (instance.cover, instance.cover_thumb, instance.cover_original):
                if file:
                    file.delete(save=False)
            instance.cover = None
            instance.cover_thumb = None
            instance.cover_original = None
            instance.cover_status = NewsPost.CoverStatus.READY
        instance.save()

        if cover:
            self._queue_processing(instance)
        return instance


class CommentSerializer(serializers.ModelSerializer):
    """
    Комментарий в ветке.

    Текст скрыт для всех, кроме администраторов, если комментарий
    заблокирован фильтром: содержимое видно только в панели модерации.
    """

    author = NewsAuthorSerializer(read_only=True)
    text = serializers.SerializerMethodField()
    is_blocked = serializers.BooleanField(read_only=True)

    class Meta:
        model = NewsComment
        fields = [
            'id', 'post', 'parent', 'author', 'text', 'status',
            'is_blocked', 'created_at',
        ]

    def get_text(self, obj: NewsComment) -> str:
        request = self.context.get('request')
        is_admin = bool(
            request
            and request.user.is_authenticated
            and getattr(request.user, 'is_admin', False)
        )
        if obj.is_blocked and not is_admin:
            return ''
        return obj.text


class CommentCreateSerializer(serializers.Serializer):
    """Форма нового комментария/ответа."""

    text = serializers.CharField()
    parent = serializers.PrimaryKeyRelatedField(
        queryset=NewsComment.objects.all(),
        required=False,
        allow_null=True,
    )

    def validate_text(self, value: str) -> str:
        value = value.strip()
        max_length = getattr(settings, 'NEWS_COMMENT_MAX_LENGTH', 2000)
        if not value:
            raise serializers.ValidationError('Комментарий не может быть пустым.')
        if len(value) > max_length:
            raise serializers.ValidationError(
                f'Комментарий слишком длинный: максимум {max_length} символов.'
            )
        return value

    def validate_parent(self, value):
        post = self.context.get('post')
        if value is not None and post is not None and value.post_id != post.pk:
            raise serializers.ValidationError(
                'Отвечать можно только на комментарии этой новости.'
            )
        return value


class BlockedCommentSerializer(CommentSerializer):
    """Комментарий в списке модерации: текст виден всегда, есть заголовок новости."""

    post_title = serializers.CharField(source='post.title', read_only=True)

    class Meta(CommentSerializer.Meta):
        fields = CommentSerializer.Meta.fields + ['post_title']
