"""
WebSocket-соединения раздела новостей.

Клиент (админ-панель фронтенда) подключается к /ws/notifications/?token=<JWT>.
Токен проверяется middleware (JWTAuthMiddleware) до принятия соединения,
в группу попадают только администраторы — остальным соединение закрывается.
"""

from __future__ import annotations

from channels.generic.websocket import AsyncJsonWebsocketConsumer


class AdminNotificationsConsumer(AsyncJsonWebsocketConsumer):
    """Личный канал модератора: события о заблокированных комментариях."""

    GROUP = 'news-admins'

    async def connect(self) -> None:
        user = self.scope.get('user')
        is_admin = bool(user and user.is_authenticated and getattr(user, 'is_admin', False))
        if not is_admin:
            # 4403 — «закрыто по правам», клиент не должен переподключаться.
            await self.close(code=4403)
            return

        self.user = user
        await self.channel_layer.group_add(self.GROUP, self.channel_name)
        await self.accept()
        await self.send_json({
            'event': 'connected',
            'payload': {'user_id': user.id, 'first_name': user.first_name},
        })

    async def disconnect(self, code: int) -> None:
        if hasattr(self, 'channel_layer'):
            await self.channel_layer.group_discard(self.GROUP, self.channel_name)

    async def news_event(self, event: dict) -> None:
        """Обработчик сообщений группы (type: news.event)."""
        await self.send_json({
            'event': event.get('event', 'message'),
            'payload': event.get('payload', {}),
        })
