import uuid

from django.db import models


def _avatar_name() -> str:
    return uuid.uuid4().hex


def _original_upload_to(instance, filename: str) -> str:
    """Промежуточное хранилище оригиналов (удаляется после обработки)."""
    return f'clergy/originals/{instance.pk or "tmp"}/{_avatar_name()}'


def _photo_upload_to(instance, filename: str) -> str:
    return f'clergy/photos/{instance.pk or "tmp"}/{_avatar_name()}'


def _avatar_upload_to(instance, filename: str) -> str:
    return f'clergy/avatars/{instance.pk or "tmp"}/{_avatar_name()}'


class ClergyMember(models.Model):
    """Священнослужитель: карточка в списке и детальная информация.

    photo_original — исходный файл; удаляется Celery-задачей после
    обработки (WebP, квадратный кроп 1:1).

    photo_status:
      ready      — обрабатывать нечего (нет фото) или оно уже готово
      processing — файл на конвертации
      pending    — файл загружен, ожидает очереди
      error      — конвертация провалилась
    """

    class PhotoStatus(models.TextChoices):
        PENDING = 'pending', 'Ожидает обработки'
        PROCESSING = 'processing', 'Обрабатывается'
        READY = 'ready', 'Готов'
        ERROR = 'error', 'Ошибка'

    class PhotoShape(models.TextChoices):
        CIRCLE = 'circle', 'Круг'
        SQUARE = 'square', 'Квадрат'
        PORTRAIT = 'portrait', 'Прямоугольник'

    # --- Обязательные поля карточки ---

    rank = models.CharField('сан', max_length=100)
    last_name = models.CharField('фамилия', max_length=100)
    first_name = models.CharField('имя', max_length=100)
    patronymic = models.CharField('отчество', max_length=100, blank=True)
    position = models.CharField('должность', max_length=200)

    # --- Фото ---

    photo_original = models.FileField(
        'фото (оригинал)',
        upload_to=_original_upload_to,
        null=True,
        blank=True,
        help_text='Исходный файл — удаляется после обработки.',
    )
    photo = models.FileField(
        'фото',
        upload_to=_photo_upload_to,
        null=True,
        blank=True,
        help_text='Обработанный вариант (WebP, 1:1).',
    )
    photo_avatar = models.FileField(
        'фото (аватар)',
        upload_to=_avatar_upload_to,
        null=True,
        blank=True,
        help_text='Миниатюра для списка.',
    )
    photo_status = models.CharField(
        'статус фото',
        max_length=12,
        choices=PhotoStatus.choices,
        default=PhotoStatus.READY,
        db_index=True,
    )
    photo_shape = models.CharField(
        'форма кадра',
        max_length=12,
        choices=PhotoShape.choices,
        default=PhotoShape.CIRCLE,
        help_text='Форма обрезанного фото (Circle/Square/Portrait)',
    )

    # --- Должности и место служения ---

    deanery = models.CharField('благочиние', max_length=255, blank=True)
    current_position = models.CharField(
        'текущая должность', max_length=255, blank=True
    )

    temple = models.CharField('храм', max_length=255, blank=True)
    city = models.CharField('город', max_length=100, blank=True)
    street = models.CharField('улица', max_length=150, blank=True)
    house_number = models.CharField('дом', max_length=20, blank=True)

    # --- Биография ---

    biography = models.TextField('биография', blank=True)

    # --- Образование ---

    secular_education_level = models.CharField(
        'уровень светского образования', max_length=100, blank=True
    )

    # --- Хиротонии ---

    deacon_ordination_date = models.DateField(
        'диаконская хиротония (дата)', null=True, blank=True
    )
    deacon_ordination_bishop = models.CharField(
        'диаконская хиротония (епископ)', max_length=255, blank=True
    )
    deacon_ordination_temple = models.CharField(
        'диаконская хиротония (храм)', max_length=255, blank=True
    )

    priest_ordination_date = models.DateField(
        'иерейская хиротония (дата)', null=True, blank=True
    )
    priest_ordination_bishop = models.CharField(
        'иерейская хиротония (епископ)', max_length=255, blank=True
    )
    priest_ordination_temple = models.CharField(
        'иерейская хиротония (храм)', max_length=255, blank=True
    )

    # --- Личные данные ---

    name_day = models.DateField('день тезоименитства', null=True, blank=True)
    birth_date = models.DateField('дата рождения', null=True, blank=True)

    # --- Служебное ---

    is_published = models.BooleanField(
        'опубликован',
        default=True,
        help_text='Неопубликованные видны только администраторам.',
    )
    sort_order = models.IntegerField('порядок', default=0, db_index=True)
    created_at = models.DateTimeField('создан', auto_now_add=True)
    updated_at = models.DateTimeField('обновлён', auto_now=True)

    class Meta:
        verbose_name = 'священнослужитель'
        verbose_name_plural = 'духовенство'
        ordering = ['sort_order', 'last_name', 'first_name']

    def __str__(self) -> str:
        return f'{self.rank} {self.last_name} {self.first_name}'

    @property
    def full_name(self) -> str:
        """ФИО в прямом порядке: Имя Отчество Фамилия."""
        parts = (self.first_name, self.patronymic, self.last_name)
        return ' '.join(p for p in parts if p)

    @property
    def surname_name(self) -> str:
        """Краткое имя для карточки: Фамилия Имя."""
        return f'{self.last_name} {self.first_name}'.strip()

    @property
    def full_address(self) -> str:
        """Полный адрес: храм, город, улица, дом."""
        parts = [p for p in (self.temple, self.city, self.street) if p]
        if self.house_number:
            parts.append(f'д. {self.house_number}')
        return ', '.join(parts)


class MemberRole(models.Model):
    """Должность (роль) священнослужителя — пункт маркированного списка."""

    member = models.ForeignKey(
        ClergyMember,
        verbose_name='священнослужитель',
        related_name='member_roles',
        on_delete=models.CASCADE,
    )
    title = models.CharField('должность', max_length=255)
    sort_order = models.IntegerField('порядок', default=0)

    class Meta:
        verbose_name = 'должность'
        verbose_name_plural = 'должности'
        ordering = ['sort_order', 'title']

    def __str__(self) -> str:
        return self.title


class EducationEntry(models.Model):
    """Запись об образовании (светском или духовном)."""

    class Kind(models.TextChoices):
        SECULAR = 'secular', 'Светское'
        SPIRITUAL = 'spiritual', 'Духовное'

    member = models.ForeignKey(
        ClergyMember,
        verbose_name='священнослужитель',
        related_name='education_entries',
        on_delete=models.CASCADE,
    )
    kind = models.CharField('тип', max_length=10, choices=Kind.choices)
    year = models.CharField('год', max_length=20, blank=True)
    institution = models.CharField('учебное заведение', max_length=300)
    specialty = models.CharField('специальность', max_length=300, blank=True)
    sort_order = models.IntegerField('порядок', default=0)

    class Meta:
        verbose_name = 'образование'
        verbose_name_plural = 'образование'
        ordering = ['sort_order', 'year']

    def __str__(self) -> str:
        return f'{self.year} — {self.institution}'


class AwardEntry(models.Model):
    """Награда священнослужителя."""

    member = models.ForeignKey(
        ClergyMember,
        verbose_name='священнослужитель',
        related_name='award_entries',
        on_delete=models.CASCADE,
    )
    year = models.CharField('год', max_length=20, blank=True)
    title = models.CharField('награда', max_length=300)
    sort_order = models.IntegerField('порядок', default=0)

    class Meta:
        verbose_name = 'награда'
        verbose_name_plural = 'награды'
        ordering = ['sort_order', '-year']

    def __str__(self) -> str:
        return f'{self.year} — {self.title}'
