from django.conf import settings
from rest_framework import serializers

from apps.core.models import SiteSettings
from apps.gallery.storage import storage_url


class SiteSettingsSerializer(serializers.ModelSerializer):
    """Публичное представление настроек сайта (тексты + URL файлов)."""

    site_logo_url = serializers.SerializerMethodField()
    hero_image_url = serializers.SerializerMethodField()
    hero_image_shape = serializers.CharField(read_only=True)
    hero_image_crop = serializers.SerializerMethodField()

    class Meta:
        model = SiteSettings
        fields = [
            'site_name', 'site_subtitle', 'site_icon', 'site_logo_url',
            'hero_eyebrow', 'hero_title', 'hero_text',
            'hero_icon', 'hero_image_url', 'hero_image_shape', 'hero_image_crop',
            'hero_image_fit',
            'hero_btn1_label', 'hero_btn1_icon', 'hero_btn1_link',
            'hero_btn2_label', 'hero_btn2_icon', 'hero_btn2_link',
            'maintenance_mode',
        ]

    def get_site_logo_url(self, obj: SiteSettings) -> str:
        return storage_url(obj.site_logo.name) if obj.site_logo else ''

    def get_hero_image_url(self, obj: SiteSettings) -> str:
        return storage_url(obj.hero_image.name) if obj.hero_image else ''

    def get_hero_image_crop(self, obj: SiteSettings) -> dict:
        """Кадрирование hero: пустое значение отдаём полным дефолтным кадром."""
        crop = obj.hero_image_crop or {}
        if not all(key in crop for key in ('x', 'y', 'width', 'height')):
            return {'x': 0.5, 'y': 0.5, 'width': 1.0, 'height': 1.0}
        return crop


class SiteSettingsWriteSerializer(serializers.ModelSerializer):
    """
    Правка настроек администратором.

    Файлы приходят в multipart; удаление — отдельными флагами,
    как в разделе «Духовенство».
    """

    site_logo = serializers.FileField(write_only=True, required=False, allow_null=True)
    hero_image = serializers.FileField(write_only=True, required=False, allow_null=True)
    remove_site_logo = serializers.BooleanField(
        write_only=True, required=False, default=False
    )
    remove_hero_image = serializers.BooleanField(
        write_only=True, required=False, default=False
    )
    hero_image_shape = serializers.ChoiceField(
        write_only=True, required=False,
        choices=['circle', 'oval', 'oval-vertical', 'square', 'rectangle', 'vertical'],
    )
    hero_image_crop = serializers.JSONField(write_only=True, required=False)
    hero_image_fit = serializers.ChoiceField(
        write_only=True, required=False,
        choices=['blend', 'plain'],
    )

    class Meta:
        model = SiteSettings
        fields = [
            'site_name', 'site_subtitle', 'site_icon',
            'site_logo', 'remove_site_logo',
            'hero_eyebrow', 'hero_title', 'hero_text',
            'hero_icon', 'hero_image', 'remove_hero_image',
            'hero_image_shape', 'hero_image_crop', 'hero_image_fit',
            'hero_btn1_label', 'hero_btn1_icon', 'hero_btn1_link',
            'hero_btn2_label', 'hero_btn2_icon', 'hero_btn2_link',
            'maintenance_mode',
        ]

    def _validate_icon(self, value: str) -> str:
        value = value.strip()
        if not value:
            return ''
        if len(value) > 50 or not value.replace('_', '').replace('-', '').isalnum():
            raise serializers.ValidationError(
                'Иконка — короткое имя Material Symbols (например, church).'
            )
        return value

    def validate_site_icon(self, value: str) -> str:
        return self._validate_icon(value)

    def validate_hero_icon(self, value: str) -> str:
        return self._validate_icon(value)

    def validate_site_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите название храма.')
        return value

    def validate_hero_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите заголовок hero-блока.')
        return value

    def _validate_image(self, value, label: str):
        if value is None:
            return None
        allowed = ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'avif', 'svg')
        extension = (
            value.name.rsplit('.', 1)[-1].lower() if '.' in value.name else ''
        )
        if extension not in allowed:
            raise serializers.ValidationError(
                f'{label} может быть изображением (JPG, PNG, WebP, SVG и т.п.).'
            )
        limit_mb = getattr(settings, 'SITE_ASSETS_MAX_UPLOAD_MB', 10)
        if value.size > limit_mb * 1024 * 1024:
            raise serializers.ValidationError(
                f'Файл больше {limit_mb} МБ.'
            )
        return value

    def validate_site_logo(self, value):
        return self._validate_image(value, 'Логотип')

    def validate_hero_image(self, value):
        return self._validate_image(value, 'Изображение hero')

    def validate_hero_image_crop(self, value):
        if not value:
            return {}
        allowed_keys = ('x', 'y', 'width', 'height')
        cleaned = {}
        for key in allowed_keys:
            raw = value.get(key)
            if raw is None:
                cleaned[key] = 0.5 if key in ('x', 'y') else 1.0
                continue
            try:
                num = float(raw)
            except (TypeError, ValueError):
                raise serializers.ValidationError(
                    f'hero_image_crop.{key} — число от 0 до 1.'
                )
            cleaned[key] = min(max(num, 0.0), 1.0)
        if cleaned['width'] < 0.05 or cleaned['height'] < 0.05:
            raise serializers.ValidationError(
                'Область кадра слишком мала (минимум 5% от изображения).'
            )
        return cleaned

    def update(self, instance: SiteSettings, validated_data) -> SiteSettings:
        remove_logo = validated_data.pop('remove_site_logo', False)
        remove_image = validated_data.pop('remove_hero_image', False)

        for field, value in validated_data.items():
            if field in ('site_logo', 'hero_image'):
                if value:
                    old = getattr(instance, field)
                    if old:
                        old.delete(save=False)
                    setattr(instance, field, value)
                continue
            setattr(instance, field, value)

        if remove_logo:
            if instance.site_logo:
                instance.site_logo.delete(save=False)
            instance.site_logo = None
        if remove_image:
            if instance.hero_image:
                instance.hero_image.delete(save=False)
            instance.hero_image = None

        instance.save()
        return instance
