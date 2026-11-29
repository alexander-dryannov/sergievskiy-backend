from rest_framework import serializers
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.core.models import SiteSettings, User


class UserListSerializer(serializers.ModelSerializer):
    """Краткая информация о пользователе (для списков)."""

    class Meta:
        model = User
        fields = ['id', 'email', 'first_name', 'last_name', 'role', 'created_at']
        read_only_fields = fields


class UserAdminSerializer(serializers.ModelSerializer):
    """
    Полная информация о пользователе для суперадмина.

    Привилегии Django (is_staff / is_superuser) не принимаются из запроса,
    а выводятся из роли — это исключает рассинхронизацию role и флагов.
    """

    class Meta:
        model = User
        fields = [
            'id', 'email', 'first_name', 'last_name', 'role',
            'is_active', 'is_staff', 'is_superuser',
            'created_at', 'updated_at', 'last_login',
        ]
        read_only_fields = [
            'id', 'is_staff', 'is_superuser',
            'created_at', 'updated_at', 'last_login',
        ]

    def update(self, instance: User, validated_data):
        # Суперадмин не может понизить сам себя — иначе останется без доступа
        if instance.is_superadmin and 'role' in validated_data:
            validated_data['role'] = User.Role.SUPERADMIN

        if 'role' in validated_data:
            role = validated_data['role']
            validated_data['is_staff'] = role in (
                User.Role.SUPERADMIN, User.Role.ADMIN,
            )
            validated_data['is_superuser'] = role == User.Role.SUPERADMIN

        return super().update(instance, validated_data)


class ProfileSerializer(serializers.ModelSerializer):
    """
    Профиль текущего пользователя.

    Пользователь может менять только имя и фамилию. Роль, email и флаги
    доступа доступны лишь на чтение — иначе любой прихожанин мог бы
    выдать себе права администратора.
    """

    class Meta:
        model = User
        fields = [
            'id', 'email', 'first_name', 'last_name', 'role',
            'is_active', 'created_at',
        ]
        read_only_fields = [
            'id', 'email', 'role', 'is_active', 'created_at',
        ]


class RegisterSerializer(serializers.ModelSerializer):
    """Сериализатор регистрации."""

    password = serializers.CharField(
        write_only=True,
        required=True,
        min_length=8,
        style={'input_type': 'password'},
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        min_length=8,
        style={'input_type': 'password'},
    )

    class Meta:
        model = User
        fields = ['email', 'first_name', 'last_name', 'password', 'password_confirm']

    def validate(self, data):
        # Регистрация во время работ бессмысленна: войти всё равно нельзя.
        settings_obj = SiteSettings.objects.first()
        if settings_obj and settings_obj.maintenance_mode:
            raise serializers.ValidationError(
                'На сайте ведутся технические работы. Регистрация временно недоступна.'
            )
        if data['password'] != data['password_confirm']:
            raise serializers.ValidationError({
                'password_confirm': 'Пароли не совпадают',
            })
        return data

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        user = User.objects.create_user(password=password, **validated_data)
        return user


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """JWT-токены + данные пользователя в ответе."""

    def validate(self, attrs):
        data = super().validate(attrs)

        # В режиме «ведутся работы» пускаем только администраторов:
        # остальным вход закрыт, пока режим не выключат.
        settings_obj = SiteSettings.objects.first()
        if settings_obj and settings_obj.maintenance_mode and not self.user.is_admin:
            raise AuthenticationFailed(
                'На сайте ведутся технические работы. '
                'Вход доступен только администраторам.',
                code='maintenance_mode',
            )

        data['user'] = ProfileSerializer(self.user).data
        return data


class ChangePasswordSerializer(serializers.Serializer):
    """Смена пароля."""

    current_password = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, min_length=8)

    def validate_current_password(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('Неверный текущий пароль')
        return value
