from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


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
