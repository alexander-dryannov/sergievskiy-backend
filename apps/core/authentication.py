"""Кастомная JWT-аутентификация: разлогин при сохранении настроек сайта."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.core.models import SiteSettings

logger = logging.getLogger(__name__)


class MaintenanceJWTAuthentication(JWTAuthentication):
    """
    Расширяет стандартную JWT-аутентификацию.

    Любое сохранение настроек сайта (django-admin или админка на сайте)
    обновляет SiteSettings.auth_invalid_before. Токены простых
    пользователей, выпущенные раньше этой отметки, отклоняются — они
    оказываются разлогинены. Администраторы остаются залогинены всегда:
    иначе включить/выключить режим работ было бы невозможно.
    """

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None

        user, validated_token = result

        # Админам доступ всегда — они могут выключить режим работ.
        if user.is_admin:
            return result

        try:
            settings_obj = SiteSettings.objects.first()
            invalid_before = settings_obj.auth_invalid_before if settings_obj else None
            if invalid_before:
                iat = validated_token.get('iat')
                if iat is not None:
                    issued_at = datetime.fromtimestamp(int(iat), tz=timezone.utc)
                    if issued_at < invalid_before:
                        raise exceptions.AuthenticationFailed(
                            'Сессия устарела. Войдите снова.',
                            code='token_invalidated',
                        )
        except exceptions.AuthenticationFailed:
            raise
        except Exception:
            logger.warning('Ошибка проверки инвалидации токена', exc_info=True)

        return result
