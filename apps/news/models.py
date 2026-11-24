import uuid

from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from apps.core.models import User


def _cover_name() -> str:
    return uuid.uuid4().hex


def _original_upload_to(instance, filename: str) -> str:
    """Промежуточное хранилище оригиналов (удаляется после обработки)."""
    return f'news/originals/{instance.pk or "tmp"}/{_cover_name()}'


def _cover_upload_to(instance, filename: str) -> str:
    return f'news/covers/{instance.pk or "tmp"}/{_cover_name()}'


def _cover_thumb_upload_to(instance, filename: str) -> str:
    return f'news/thumbs/{instance.pk or "tmp"}/{_cover_name()}'


class NewsPost(models.Model):
    """Публикация в разделе новостей.

    cover_original — исходный файл; удаляется Celery-задачей после
    обработки (WebP, кроп 16:9).

    cover_status:
      ready     — обрабатывать нечего (нет обложки) или она уже готова
      processing — файл на конвертации
      pending   — файл загружен, ожидает очереди
      error     — конвертация провалилась
    """

    class CoverStatus(models.TextChoices):
        PENDING = 'pending', 'Ожидает обработки'
        PROCESSING = 'processing', 'Обрабатывается'
        READY = 'ready', 'Готов'
        ERROR = 'error', 'Ошибка'

    title = models.CharField('заголовок', max_length=250)
    lead = models.TextField('аннотация', blank=True)
    body = models.TextField('содержание', blank=True)

    cover_original = models.FileField(
        'обложка (оригинал)',
        upload_to=_original_upload_to,
        null=True,
        blank=True,
        help_text='Исходный файл — удаляется после обработки.',
    )
    cover = models.FileField(
        'обложка',
        upload_to=_cover_upload_to,
        null=True,
        blank=True,
        help_text='Обработанный вариант (WebP, 16:9).',
    )
    cover_thumb = models.FileField(
        'обложка (мини)',
        upload_to=_cover_thumb_upload_to,
        null=True,
        blank=True,
        help_text='Миниатюра для карточки ленты.',
    )
    cover_status = models.CharField(
        'статус обложки',
        max_length=12,
        choices=CoverStatus.choices,
        # По умолчанию обрабатывать нечего: pending ставится только когда
        # файл реально загружен и задача поставлена в очередь.
        default=CoverStatus.READY,
        db_index=True,
    )
    cover_width = models.IntegerField('ширина', null=True, blank=True)
    cover_height = models.IntegerField('высота', null=True, blank=True)

    is_published = models.BooleanField('опубликован', default=False)
    published_at = models.DateTimeField('дата публикации', null=True, blank=True)
    is_pinned = models.BooleanField('закреплена', default=False)
    allow_comments = models.BooleanField(
        'разрешить комментарии',
        default=True,
        help_text='Если выключено — кнопка комментария не показывается.',
    )

    author = models.ForeignKey(
        User,
        verbose_name='автор',
        related_name='news_posts',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField('создан', auto_now_add=True)
    updated_at = models.DateTimeField('обновлён', auto_now=True)

    class Meta:
        verbose_name = 'публикация'
        verbose_name_plural = 'публикации'
        ordering = ['-is_pinned', '-published_at', '-created_at']
        indexes = [
            models.Index(fields=['-published_at']),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def comments_count(self) -> int:
        return self.comments.filter(status=NewsComment.Status.PUBLISHED).count()

    def save(self, *args, **kwargs):
        # Первая публикация фиксирует дату: лента сортируется по ней,
        # а черновик не должен «прыгать» при каждой правке.
        if self.is_published and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)


class NewsComment(models.Model):
    """Комментарий к публикации с вложенными ответами.

    status:
      published — виден всем
      blocked   — скрыт (мат), доступен только модераторам
    """

    class Status(models.TextChoices):
        PUBLISHED = 'published', 'Опубликован'
        BLOCKED = 'blocked', 'Заблокирован'

    post = models.ForeignKey(
        NewsPost,
        verbose_name='публикация',
        related_name='comments',
        on_delete=models.CASCADE,
    )
    author = models.ForeignKey(
        User,
        verbose_name='автор',
        related_name='news_comments',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    parent = models.ForeignKey(
        'self',
        verbose_name='родительский комментарий',
        related_name='replies',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    text = models.TextField('текст', max_length=2000)
    status = models.CharField(
        'статус',
        max_length=12,
        choices=Status.choices,
        default=Status.PUBLISHED,
        db_index=True,
    )
    created_at = models.DateTimeField('создан', auto_now_add=True)

    class Meta:
        verbose_name = 'комментарий'
        verbose_name_plural = 'комментарии'
        ordering = ['created_at']

    def __str__(self) -> str:
        author = self.author.first_name if self.author else 'Аноним'
        return f'Комментарий {self.pk} от {author}'

    @property
    def is_blocked(self) -> bool:
        return self.status == self.Status.BLOCKED
