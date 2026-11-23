from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsSuperadmin(BasePermission):
    """Доступ только для суперадмина."""

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_superadmin
        )


class IsAdminOrSuperadmin(BasePermission):
    """Доступ для админа и суперадмина (модерация контента)."""

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_admin
        )


class IsAdminOrReadOnly(BasePermission):
    """Запись — только админ/суперадмин. Чтение — всем."""

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_admin
        )


class IsOwnerOrAdmin(BasePermission):
    """Объект доступен владельцу или админу/суперадмину."""

    def has_object_permission(self, request, view, obj) -> bool:
        if request.user.is_admin:
            return True
        # Ожидаем, что у объекта есть поле .user или он сам — пользователь
        owner = getattr(obj, 'user', obj)
        return owner == request.user
