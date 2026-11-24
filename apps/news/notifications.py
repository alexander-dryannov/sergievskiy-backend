"""
Уведомления администраторам в реальном времени.

События публикуются в группу Channels «news-admins»; в группу входят
WebSocket-соединения администраторов (см. consumers.py). Отправка —
через канал-слой (Redis в docker, in-memory в dev при желании).
"""

from __future__ import annotations

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)

ADMIN_GROUP = 'news-admins'


def publish_admin_event(event_type: str, payload: dict) -> None:
    """
    Шлёт событие всем подключённым администраторам.

    Ошибка канала (Redis недоступен) не должна ломать пользовательское
    действие: комментарий уже сохранён, уведомление — приятное дополнение.
    """
    try:
        layer = get_channel_layer()
        if layer is None:
            return
        async_to_sync(layer.group_send)(
            ADMIN_GROUP,
            {'type': 'news.event', 'event': event_type, 'payload': payload},
        )
    except Exception:  # noqa: BLE001 - уведомления не критичны для запроса
        logger.exception('Не удалось отправить WS-уведомление "%s"', event_type)
