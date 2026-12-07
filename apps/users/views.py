from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.core.models import User
from apps.core.permissions import IsSuperadmin
from apps.users.serializers import (
    ChangePasswordSerializer,
    CustomTokenObtainPairSerializer,
    MaintenanceTokenRefreshSerializer,
    ProfileSerializer,
    RegisterSerializer,
    UserAdminSerializer,
    UserListSerializer,
)


# --- JWT Auth ---

class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


class MaintenanceTokenRefreshView(TokenRefreshView):
    """Refresh тоже закрыт для прихожан в режиме работ и после разлогина."""

    serializer_class = MaintenanceTokenRefreshSerializer


# --- Registration ---

class RegisterView(generics.CreateAPIView):
    """Регистрация нового пользователя."""

    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {'message': 'Пользователь успешно зарегистрирован', 'user': ProfileSerializer(user).data},
            status=status.HTTP_201_CREATED,
        )


# --- User CRUD ---

class UserListView(generics.ListAPIView):
    """Список пользователей (суперадмин)."""

    permission_classes = [IsSuperadmin]
    serializer_class = UserListSerializer

    def get_queryset(self):
        return User.objects.all().order_by('-created_at')


class UserDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Детали / редактирование / удаление пользователя (суперадмин)."""

    permission_classes = [IsSuperadmin]
    serializer_class = UserAdminSerializer

    def get_queryset(self):
        return User.objects.all()


# --- Profile ---

class ProfileView(generics.RetrieveUpdateAPIView):
    """Профиль текущего пользователя (без права менять роль и флаги)."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = ProfileSerializer

    def get_object(self):
        return self.request.user


# --- Password ---

class ChangePasswordView(generics.UpdateAPIView):
    """Смена пароля текущего пользователя."""

    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        return ChangePasswordSerializer

    def get_object(self):
        return self.request.user

    def update(self, request, *args, **kwargs):
        user = self.get_object()
        serializer = self.get_serializer(
            data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data['new_password'])
        user.save()
        return Response(
            {'message': 'Пароль успешно изменён'},
            status=status.HTTP_200_OK,
        )
