from datetime import timedelta

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Custom user manager that uses email instead of username."""

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        if not email:
            raise ValueError('Email обязателен')
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.full_clean()
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str, **extra_fields):
        extra_fields.setdefault('role', User.Role.SUPERADMIN)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    """
    Custom user model for the church website.

    Roles:
      - superadmin: полный доступ, управляет пользователями
      - admin: модерирует и добавляет контент
      - user: прихожанин, комментирует новости, публикует работы
    """

    class Role(models.TextChoices):
        SUPERADMIN = 'superadmin', 'Суперадмин'
        ADMIN = 'admin', 'Администратор'
        USER = 'user', 'Пользователь'

    # AbstractUser has 'username' — we disable it and use email as login
    username = None
    email = models.EmailField('электронная почта', unique=True)

    first_name = models.CharField('имя', max_length=150)
    last_name = models.CharField('фамилия', max_length=150, blank=True)

    role = models.CharField(
        'роль',
        max_length=20,
        choices=Role.choices,
        default=Role.USER,
    )

    is_active = models.BooleanField('активен', default=True)

    created_at = models.DateTimeField('создан', auto_now_add=True)
    updated_at = models.DateTimeField('обновлён', auto_now=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name']

    objects = UserManager()

    class Meta:
        verbose_name = 'пользователь'
        verbose_name_plural = 'пользователи'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.email} ({self.get_role_display()})'

    # --- Role helpers ---

    @property
    def is_superadmin(self) -> bool:
        return self.role == self.Role.SUPERADMIN

    @property
    def is_admin(self) -> bool:
        return self.role in (self.Role.SUPERADMIN, self.Role.ADMIN)

    @property
    def is_parishioner(self) -> bool:
        return self.role == self.Role.USER


# --- Site settings ---


class SiteSettings(models.Model):
    """Настройки сайта: одна запись (singleton)."""

    class Meta:
        verbose_name = 'настройки сайта'
        verbose_name_plural = 'настройки сайта'

    # --- Шапка (BrandMark) ---

    site_name = models.CharField(
        'название храма (шапка)',
        max_length=150,
        default='Сергиевский храм',
        help_text='Отображается в шапке сайта.',
    )
    site_subtitle = models.CharField(
        'подзаголовок (шапка)',
        max_length=150,
        default='Приходской сайт',
        blank=True,
    )
    site_icon = models.CharField(
        'иконка шапки',
        max_length=50,
        default='church',
        help_text='Название иконки Material Symbols.',
    )
    site_logo = models.FileField(
        'логотип (изображение)',
        upload_to='site/logo/',
        null=True,
        blank=True,
        help_text='Заменит иконку в шапке.',
    )

    # --- Hero-блок на главной ---

    hero_eyebrow = models.CharField(
        'подзаголовок hero',
        max_length=100,
        default='Приходская жизнь',
    )
    hero_title = models.CharField(
        'заголовок hero',
        max_length=200,
        default='Сергиевский храм',
    )
    hero_text = models.TextField(
        'текст hero',
        default='Дом молитвы и общины. Здесь вы найдёте расписание богослужений, новости прихода и возможность разделить служение с ближними.',
    )
    hero_icon = models.CharField(
        'иконка hero',
        max_length=50,
        default='church',
        help_text='Название иконки Material Symbols.',
    )
    hero_image = models.FileField(
        'изображение hero',
        upload_to='site/hero/',
        null=True,
        blank=True,
        help_text='Заменит иконку в hero-блоке.',
    )
    hero_image_shape = models.CharField(
        'форма изображения',
        max_length=20,
        default='circle',
        choices=(
            ('circle', 'Круг'),
            ('oval', 'Овал горизонтальный'),
            ('oval-vertical', 'Овал вертикальный'),
            ('square', 'Квадрат'),
            ('rectangle', 'Прямоугольник'),
            ('vertical', 'Вертикальный'),
        ),
        help_text='Форма контейнера изображения на главной.',
    )
    hero_image_crop = models.JSONField(
        'кроп изображения',
        default=dict,
        blank=True,
        help_text='Координаты и размер области кадра в процентах от оригинала. '
                  'Формат: {"x": 0.5, "y": 0.5, "width": 0.8, "height": 0.8}.',
    )
    hero_image_fit = models.CharField(
        'оформление изображения',
        max_length=10,
        default='blend',
        choices=(
            ('blend', 'Вписать в дизайн'),
            ('plain', 'Как есть'),
        ),
        help_text='«Вписать в дизайн» — паспарту, вуаль и приглушённый цвет. '
                  '«Как есть» — исходная картинка в тонкой рамке.',
    )

    # --- Кнопки hero ---

    hero_btn1_label = models.CharField(
        'первая кнопка (лейбл)',
        max_length=100,
        default='Расписание богослужений',
    )
    hero_btn1_icon = models.CharField(
        'первая кнопка (иконка)',
        max_length=50,
        default='event',
    )
    hero_btn1_link = models.CharField(
        'первая кнопка (ссылка)',
        max_length=255,
        default='/schedule',
    )
    hero_btn2_label = models.CharField(
        'вторая кнопка (лейбл)',
        max_length=100,
        default='Новости прихода',
    )
    hero_btn2_icon = models.CharField(
        'вторая кнопка (иконка)',
        max_length=50,
        default='arrow_forward',
    )
    hero_btn2_link = models.CharField(
        'вторая кнопка (ссылка)',
        max_length=255,
        default='/news',
    )

    # --- Работы на сайте ---

    maintenance_mode = models.BooleanField(
        'ведутся работы',
        default=False,
        help_text='Закрывает сайт для посетителей: доступны только администраторы.',
    )
    auth_invalid_before = models.DateTimeField(
        'разлогинить до',
        null=True,
        blank=True,
        editable=False,
        help_text='Токены, выданные раньше этой отметки, недействительны.',
    )

    created_at = models.DateTimeField('создан', auto_now_add=True)
    updated_at = models.DateTimeField('обновлён', auto_now=True)

    def __str__(self) -> str:
        return 'Настройки сайта'

    def save(self, *args, **kwargs):
        if not self.pk and SiteSettings.objects.exists():
            raise ValueError('Допускается только одна запись SiteSettings.')
        if self.pk:
            # Любое сохранение настроек — из django-admin или из админки сайта —
            # аннулирует ранее выданные токены: все, кроме администраторов,
            # оказываются разлогинены. Ленивое создание записи (публичный GET)
            # сессии не трогает — там ещё нечего аннулировать.
            #
            # claim iat в JWT целочисленный (секунды), поэтому берём конец
            # текущей секунды: иначе токен, выданный за доли секунды до
            # сохранения, считался бы свежим и остался бы валидным.
            self.auth_invalid_before = (
                timezone.now().replace(microsecond=0) + timedelta(seconds=1)
            )
        super().save(*args, **kwargs)
