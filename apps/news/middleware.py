"""
Аутентификация WebSocket по JWT.

Браузер не может задать заголовки при подключении WebSocket, поэтому
фронтенд передаёт access-токен в query-параметре: ?token=<jwt>.
Middleware проверяет его через simplejwt и подставляет scope['user'];
при отсутствии или ошибке соединения остаётся анонимным (consumer
сам решит, пускать ли анонима).
"""

from __future__ import annotations

from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken


@database_sync_to_async
def get_user(token: str):
    """Разворачивает access-токен в пользователя, если он валиден."""
    try:
        access = AccessToken(token)
    except TokenError:
        return AnonymousUser()

    from django.contrib.auth import get_user_model

    user_model = get_user_model()
    user_id = access.get('user_id')
    if user_id is None:
        return AnonymousUser()
    return user_model._default_manager.filter(pk=user_id).first() or AnonymousUser()


class JWTQueryAuthMiddleware(BaseMiddleware):
    """Channels-middleware: scope['user'] из query-параметра token=."""

    async def __call__(self, scope, receive, send):
        query = parse_qs(scope.get('query_string', b'').decode('utf-8'))
        token = (query.get('token') or [''])[0]

        if token:
            scope['user'] = await get_user(token)
        else:
            scope['user'] = AnonymousUser()

        return await super().__call__(scope, receive, send)
