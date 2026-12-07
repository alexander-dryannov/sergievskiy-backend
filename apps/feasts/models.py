import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.models import User
from apps.schedule.models import MONTHS_GENITIVE


def _file_name() -> str:
    return uuid.uuid4().hex


def _original_upload_to(instance, filename: str) -> str:
    """Промежуточное хранилище оригиналов (удаляется после обработки)."""
    return f'feasts/originals/{instance.pk or "tmp"}/{_file_name()}'


def _image_upload_to(instance, filename: str) -> str:
    return f'feasts/images/{instance.pk or "tmp"}/{_file_name()}'


class Feast(models.Model):
    """Праздник, день святого или памятный день.

    Блок на главной показывается только пока сегодняшняя дата попадает
    в диапазон start_date–end_date. Если праздник длится один день,
    end_date совпадает с start_date.

    image_shape — только оформление: одна и та же картинка показывается
    либо в горизонтальном (16:9), либо в вертикальном (3:4) кадре.
    """

    class Kind(models.TextChoices):
        FEAST = 'feast', 'Праздник'
        SAINT = 'saint', 'День святого'
        MEMORIAL = 'memorial', 'Памятный день'

    class Importance(models.TextChoices):
        NORMAL = 'normal', 'Обычный'
        GREAT = 'great', 'Великий'
        PATRONAL = 'patronal', 'Престольный'

    class ImageShape(models.TextChoices):
        HORIZONTAL = 'horizontal', 'Горизонтальный прямоугольник'
        VERTICAL = 'vertical', 'Вертикальный прямоугольник'

    class ImagePosition(models.TextChoices):
        LEFT = 'left', 'Слева от текста'
        RIGHT = 'right', 'Справа от текста'
        TOP = 'top', 'Сверху над текстом'

    class ImageStatus(models.TextChoices):
        PENDING = 'pending', 'Ожидает обработки'
        PROCESSING = 'processing', 'Обрабатывается'
        READY = 'ready', 'Готов'
        ERROR = 'error', 'Ошибка'

    title = models.CharField('название', max_length=250)
    kind = models.CharField(
        'тип',
        max_length=12,
        choices=Kind.choices,
        default=Kind.FEAST,
        db_index=True,
    )
    importance = models.CharField(
        'значимость',
        max_length=12,
        choices=Importance.choices,
        default=Importance.NORMAL,
    )
    priority = models.PositiveSmallIntegerField(
        'приоритет показа',
        default=0,
        db_index=True,
        help_text='Если на одну дату приходится несколько событий, '
                  'на главной первым показывается событие с большим приоритетом.',
    )

    lead = models.TextField(
        'краткое описание',
        blank=True,
        help_text='1–2 строки для карточки на главной.',
    )
    body = models.TextField('текст', blank=True)

    start_date = models.DateField('дата начала')
    end_date = models.DateField(
        'дата окончания',
        null=True,
        blank=True,
        help_text='Для однодневного праздника совпадает с датой начала.',
    )

    image_original = models.FileField(
        'картинка (оригинал)',
        upload_to=_original_upload_to,
        null=True,
        blank=True,
        help_text='Исходный файл — удаляется после обработки.',
    )
    image = models.FileField(
        'картинка',
        upload_to=_image_upload_to,
        null=True,
        blank=True,
        help_text='Обработанный вариант (WebP).',
    )
    image_status = models.CharField(
        'статус картинки',
        max_length=12,
        choices=ImageStatus.choices,
        default=ImageStatus.READY,
        db_index=True,
    )
    image_width = models.IntegerField('ширина', null=True, blank=True)
    image_height = models.IntegerField('высота', null=True, blank=True)
    image_shape = models.CharField(
        'форма картинки',
        max_length=12,
        choices=ImageShape.choices,
        default=ImageShape.HORIZONTAL,
    )
    image_position = models.CharField(
        'положение картинки на главной',
        max_length=12,
        choices=ImagePosition.choices,
        default=ImagePosition.LEFT,
        help_text='Слева или справа от текста, либо сверху над текстом.',
    )
    page_image_position = models.CharField(
        'положение картинки на странице',
        max_length=12,
        choices=ImagePosition.choices,
        default=ImagePosition.TOP,
        help_text='Как картинка располагается на странице праздника.',
    )
    image_alt = models.CharField(
        'описание картинки (alt)',
        max_length=250,
        blank=True,
    )

    link_url = models.CharField(
        'ссылка «Подробнее»',
        max_length=500,
        blank=True,
        help_text='Необязательно: относительный адрес или http(s)-ссылка.',
    )
    link_label = models.CharField(
        'подпись ссылки',
        max_length=100,
        blank=True,
        help_text='По умолчанию — «Подробнее».',
    )

    is_published = models.BooleanField(
        'опубликован',
        default=False,
        help_text='Черновик виден только администраторам.',
    )

    author = models.ForeignKey(
        User,
        verbose_name='автор',
        related_name='feasts',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField('создан', auto_now_add=True)
    updated_at = models.DateTimeField('обновлён', auto_now=True)

    class Meta:
        verbose_name = 'праздник'
        verbose_name_plural = 'праздники'
        ordering = ['-start_date', '-created_at']
        indexes = [
            models.Index(fields=['start_date', 'end_date']),
            models.Index(fields=['-start_date']),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def date_range_display(self) -> str:
        """«12 апреля 2027» или «12–18 апреля 2027»."""
        if not self.start_date:
            return ''
        end = self.end_date or self.start_date
        start = self.start_date
        if start == end:
            return f'{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year}'
        if start.month == end.month and start.year == end.year:
            return (
                f'{start.day}–{end.day} '
                f'{MONTHS_GENITIVE[end.month - 1]} {end.year}'
            )
        return (
            f'{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year} – '
            f'{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}'
        )

    @property
    def duration_days(self) -> int:
        if not self.start_date:
            return 0
        end = self.end_date or self.start_date
        return (end - self.start_date).days + 1

    @property
    def is_active(self) -> bool:
        """Попадает ли сегодняшняя дата в период праздника."""
        if not self.start_date:
            return False
        today = timezone.localdate()
        end = self.end_date or self.start_date
        return self.start_date <= today <= end

    def clean(self) -> None:
        super().clean()
        if (
            self.start_date
            and self.end_date
            and self.end_date < self.start_date
        ):
            raise ValidationError({
                'end_date': 'Дата окончания не может быть раньше даты начала.',
            })

    def save(self, *args, **kwargs):
        # Однодневный праздник: конец совпадает с началом.
        if self.start_date and not self.end_date:
            self.end_date = self.start_date
        super().save(*args, **kwargs)
