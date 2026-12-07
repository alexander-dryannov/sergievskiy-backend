from django.conf import settings
from django.http import QueryDict
from rest_framework import serializers

from apps.feasts.models import Feast
from apps.gallery.storage import storage_url
from apps.news.sanitize import sanitize_html


class FeastSerializer(serializers.ModelSerializer):
    """Публичное представление праздника (и карточка в админ-списке)."""

    kind_display = serializers.CharField(source='get_kind_display', read_only=True)
    importance_display = serializers.CharField(
        source='get_importance_display', read_only=True
    )
    image_url = serializers.SerializerMethodField()
    date_range_display = serializers.CharField(read_only=True)
    duration_days = serializers.IntegerField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = Feast
        fields = [
            'id', 'title', 'kind', 'kind_display',
            'importance', 'importance_display', 'priority',
            'lead', 'body',
            'start_date', 'end_date', 'date_range_display',
            'duration_days', 'is_active',
            'image_url', 'image_shape', 'image_position', 'page_image_position',
            'image_alt', 'image_status',
            'link_url', 'link_label',
            # Флаг нужен админ-ленте; для публики безвреден.
            'is_published',
            'created_at', 'updated_at',
        ]

    def get_image_url(self, obj: Feast) -> str:
        return storage_url(obj.image.name) if obj.image else ''


class FeastWriteSerializer(serializers.ModelSerializer):
    """Создание/правка праздника администратором."""

    image = serializers.FileField(write_only=True, required=False, allow_null=True)
    remove_image = serializers.BooleanField(
        write_only=True, required=False, default=False
    )

    class Meta:
        model = Feast
        fields = [
            'id', 'title', 'kind', 'importance', 'priority',
            'lead', 'body', 'start_date', 'end_date',
            'image', 'remove_image', 'image_shape', 'image_position',
            'page_image_position', 'image_alt',
            'link_url', 'link_label', 'is_published',
        ]
        read_only_fields = ['id']

    def to_internal_value(self, data):
        # Multipart присылает всё строками: пустые даты ломают DateField,
        # а пустой приоритет — IntegerField.
        if isinstance(data, QueryDict):
            data = data.dict()
        else:
            data = dict(data)
        for field in ('start_date', 'end_date'):
            if data.get(field) == '':
                data[field] = None
        if data.get('priority') == '':
            data['priority'] = 0
        return super().to_internal_value(data)

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите название праздника.')
        return value

    def validate_lead(self, value: str) -> str:
        return value.strip()

    def validate_body(self, value: str) -> str:
        # XSS-фильтр: в базу уходит только разрешённая разметка QEditor.
        return sanitize_html(value)

    def validate_link_url(self, value: str) -> str:
        value = value.strip()
        if not value:
            return ''
        if value.startswith(('/', '#', '?')):
            return value
        scheme, sep, _ = value.partition(':')
        if sep and scheme.lower() not in ('http', 'https', 'mailto', 'tel'):
            raise serializers.ValidationError(
                'Ссылка должна быть относительной или начинаться с http(s).'
            )
        return value

    def validate_image(self, value):
        if value is None:
            return None
        allowed = ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'avif', 'tif', 'tiff')
        extension = value.name.rsplit('.', 1)[-1].lower() if '.' in value.name else ''
        if extension not in allowed:
            raise serializers.ValidationError(
                'Картинкой может быть изображение (JPG, PNG, WebP и т.п.).'
            )
        limit_mb = getattr(settings, 'FEAST_MAX_UPLOAD_MB', 10)
        if value.size > limit_mb * 1024 * 1024:
            raise serializers.ValidationError(
                f'Файл картинки больше {limit_mb} МБ.'
            )
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if end is None:
            end = start
        if start and end and end < start:
            raise serializers.ValidationError({
                'end_date': 'Дата окончания не может быть раньше даты начала.',
            })
        return attrs

    def _queue_processing(self, feast: Feast) -> None:
        from django.db import transaction

        from apps.feasts.tasks import process_image

        transaction.on_commit(lambda: process_image.delay(feast.pk))

    def create(self, validated_data) -> Feast:
        image = validated_data.pop('image', None)
        validated_data.pop('remove_image', None)
        if not validated_data.get('end_date'):
            validated_data['end_date'] = validated_data.get('start_date')
        request = self.context.get('request')
        feast = Feast(
            **validated_data,
            author=request.user if request and request.user.is_authenticated else None,
        )
        feast.save()
        if image:
            # Файл сохраняем после первого save: upload_to получает pk.
            feast.image_original = image
            feast.image_status = Feast.ImageStatus.PENDING
            feast.save(update_fields=['image_original', 'image_status'])
            self._queue_processing(feast)
        return feast

    def update(self, instance: Feast, validated_data) -> Feast:
        image = validated_data.pop('image', None)
        remove_image = validated_data.pop('remove_image', False)

        for field, value in validated_data.items():
            setattr(instance, field, value)

        # PATCH без end_date не должен сбрасывать конец периода.
        if 'end_date' in validated_data and not instance.end_date:
            instance.end_date = instance.start_date

        if image:
            for file in (instance.image, instance.image_original):
                if file:
                    file.delete(save=False)
            instance.image_original = image
            instance.image_status = Feast.ImageStatus.PENDING
        elif remove_image:
            for file in (instance.image, instance.image_original):
                if file:
                    file.delete(save=False)
            instance.image = None
            instance.image_original = None
            instance.image_status = Feast.ImageStatus.READY
            instance.image_width = None
            instance.image_height = None
        instance.save()

        if image:
            self._queue_processing(instance)
        return instance
