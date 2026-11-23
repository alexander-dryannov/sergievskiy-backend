import uuid

from django.db import models
from django.utils.text import slugify


def _media_name() -> str:
    """Уникальное имя файла: варианты не перезаписывают друг друга."""
    return uuid.uuid4().hex


def _ext(filename: str) -> str:
    return ('.' + filename.rsplit('.', 1)[-1].lower()) if '.' in filename else ''


# Для миграций upload_to должен быть функцией верхнего уровня,
# поэтому отдельная функция на каждый вид результата обработки.

def original_upload_to(instance, filename: str) -> str:
    """Промежуточное хранилище оригиналов (удаляются после обработки)."""
    return f'gallery/originals/{instance.album_id or "tmp"}/{_media_name()}{_ext(filename)}'


def image_upload_to(instance, filename: str) -> str:
    return f'gallery/images/{instance.album_id or "tmp"}/{_media_name()}{_ext(filename)}'


def thumbnail_upload_to(instance, filename: str) -> str:
    return f'gallery/thumbs/{instance.album_id or "tmp"}/{_media_name()}{_ext(filename)}'


def poster_upload_to(instance, filename: str) -> str:
    return f'gallery/posters/{instance.album_id or "tmp"}/{_media_name()}{_ext(filename)}'


def video_upload_to(instance, filename: str) -> str:
    return f'gallery/videos/{instance.album_id or "tmp"}/{_media_name()}{_ext(filename)}'


class Album(models.Model):
    """Альбом галереи: тематическая подборка фото- и видеоматериалов."""

    title = models.CharField('название', max_length=200)
    slug = models.SlugField('адрес', max_length=220, unique=True, blank=True)
    description = models.TextField('описание', blank=True)

    cover = models.ForeignKey(
        'gallery.GalleryItem',
        verbose_name='обложка',
        related_name='+',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text='Если не выбрано — обложкой считается первый готовый файл.',
    )

    is_published = models.BooleanField(
        'опубликован',
        default=False,
        help_text='Неопубликованные альбомы видны только администраторам.',
    )
    ordering = models.IntegerField('порядок', default=0, db_index=True)

    created_by = models.ForeignKey(
        'core.User',
        verbose_name='создал',
        related_name='albums',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    created_at = models.DateTimeField('создан', auto_now_add=True)
    updated_at = models.DateTimeField('обновлён', auto_now=True)

    class Meta:
        verbose_name = 'альбом'
        verbose_name_plural = 'альбомы'
        ordering = ['ordering', '-created_at', 'id']

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:220] or _media_name()[:220]
        super().save(*args, **kwargs)

    @property
    def items_count(self) -> int:
        return self.items.filter(status=GalleryItem.Status.READY).count()

    @property
    def effective_cover(self):
        """Обложка: выбранная вручную или первый готовый файл альбома."""
        if self.cover and self.cover.status == GalleryItem.Status.READY:
            return self.cover
        return (
            self.items.filter(status=GalleryItem.Status.READY)
            .order_by('ordering', 'id')
            .first()
        )


class GalleryItem(models.Model):
    """Единица контента галереи: файл-оригинал и результаты его обработки."""

    class Kind(models.TextChoices):
        IMAGE = 'image', 'Изображение'
        VIDEO = 'video', 'Видео'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Ожидает обработки'
        PROCESSING = 'processing', 'Обрабатывается'
        READY = 'ready', 'Готов'
        ERROR = 'error', 'Ошибка обработки'

    album = models.ForeignKey(
        Album,
        verbose_name='альбом',
        related_name='items',
        on_delete=models.CASCADE,
    )
    kind = models.CharField(
        'тип',
        max_length=10,
        choices=Kind.choices,
        default=Kind.IMAGE,
    )
    status = models.CharField(
        'статус обработки',
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    original = models.FileField(
        'оригинал',
        upload_to=original_upload_to,
        null=True,
        blank=True,
    )
    original_name = models.CharField('исходное имя файла', max_length=255, blank=True)

    # --- Результаты обработки изображений ---
    image = models.FileField(
        'изображение (webp)',
        upload_to=image_upload_to,
        null=True,
        blank=True,
    )
    thumbnail = models.FileField(
        'миниатюра (webp)',
        upload_to=thumbnail_upload_to,
        null=True,
        blank=True,
    )
    width = models.IntegerField('ширина', null=True, blank=True)
    height = models.IntegerField('высота', null=True, blank=True)
    rotation = models.IntegerField(
        'поворот',
        default=0,
        help_text='Угол поворота по часовой стрелке: 0, 90, 180 или 270.',
    )

    # --- Результаты обработки видео ---
    poster = models.FileField(
        'превью видео',
        upload_to=poster_upload_to,
        null=True,
        blank=True,
    )
    hls_manifest = models.FileField(
        'HLS-плейлист',
        upload_to=image_upload_to,
        null=True,
        blank=True,
    )
    hls_prefix = models.CharField(
        'каталог сегментов HLS',
        max_length=255,
        blank=True,
        help_text='Путь в хранилище, куда нарезаны сегменты видео.',
    )
    video_source = models.FileField(
        'видео (webm)',
        upload_to=video_upload_to,
        null=True,
        blank=True,
    )
    duration = models.FloatField('длительность, сек', null=True, blank=True)

    caption = models.CharField('подпись', max_length=250, blank=True)
    ordering = models.IntegerField('порядок', default=0)
    error_message = models.TextField('сообщение об ошибке', blank=True)

    created_at = models.DateTimeField('добавлен', auto_now_add=True)
    updated_at = models.DateTimeField('обновлён', auto_now=True)

    class Meta:
        verbose_name = 'файл галереи'
        verbose_name_plural = 'файлы галереи'
        ordering = ['ordering', 'id']

    def __str__(self) -> str:
        return self.original_name or f'Файл #{self.pk}'

    @property
    def aspect_ratio(self) -> float | None:
        """Отношение сторон для адаптивной сетки плиток."""
        if self.width and self.height:
            return round(self.width / self.height, 3)
        return None

    @property
    def is_ready(self) -> bool:
        return self.status == self.Status.READY

    def display_url(self) -> str:
        """Основной файл для показа: результат обработки, иначе оригинал."""
        file = self.image or self.thumbnail or self.original
        return file.url if file else ''
