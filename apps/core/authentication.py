"""Кастомная JWT-аутентификация: разлогин при сохранении настроек сайта."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.core.models import SiteSettings

logger = logging.getLogger(__name__)

MAINTENANCE_MESSAGE = (
    'На сайте ведутся технические работы. '
    'Вход доступен только администраторам.'
)
SESSION_EXPIRED_MESSAGE = 'Сессия устарела. Войдите снова.'


def token_issued_at(token) -> datetime | None:
    """Время выдачи токена из claim iat; None, если claim отсутствует."""
    iat = token.get('iat')
    if iat is None:
        return None
    try:
        return datetime.fromtimestamp(int(iat), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def session_block(user, issued_at: datetime | None) -> tuple[str, str] | None:
    """
    (код, текст) причины закрыть сессию либо None, если ограничений нет.

    Администраторы проходят всегда: иначе выключить режим работ или
    разобраться с настройками было бы некому.

    issued_at передавать не обязательно при выдаче новых токенов (вход):
    они свежее любой отметки инвалидации.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    if getattr(user, 'is_admin', False):
        return None

    settings_obj = SiteSettings.objects.first()
    if settings_obj is None:
        return None

    if settings_obj.maintenance_mode:
        return 'maintenance_mode', MAINTENANCE_MESSAGE

    # Любое сохранение настроек сайта (django-admin или админка на сайте)
    # обновляет auth_invalid_before: токены, выпущенные раньше этой отметки,
    # считаются недействительными — пользователи оказываются разлогинены.
    invalid_before = settings_obj.auth_invalid_before
    if invalid_before and issued_at is not None and issued_at < invalid_before:
        return 'token_invalidated', SESSION_EXPIRED_MESSAGE

    return None


class MaintenanceJWTAuthentication(JWTAuthentication):
    """
    Расширяет стандартную JWT-аутентификацию проверками session_block.

    Отклоняет токены, выпущенные до последнего сохранения настроек сайта,
    и любые токены прихожан, пока включён режим «ведутся работы».
    """

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None

        user, validated_token = result

        try:
            denial = session_block(user, token_issued_at(validated_token))
        except Exception:
            # Ошибка чтения настроек не должна ломать запрос: оставляем
            # результат, который определил simplejwt.
            logger.warning('Ошибка проверки инвалидации токена', exc_info=True)
            return result

        if denial is not None:
            code, message = denial
            raise exceptions.AuthenticationFailed(message, code=code)

        return result
