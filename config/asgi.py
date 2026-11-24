"""
ASGI config for config project.

Совмещает обычный HTTP (DRF) и WebSocket (Channels) в одном сервере:
образ запускается через daphne, что даёт WebSocket-уведомления модерации.
"""

import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

from django.core.asgi import get_asgi_application  # noqa: E402

# get_asgi_application() загружает приложения Django — импорты Channels
# и маршруты WebSocket должны идти после него.
_django_http = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from apps.news.middleware import JWTQueryAuthMiddleware  # noqa: E402
from apps.news.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter({
    'http': _django_http,
    'websocket': JWTQueryAuthMiddleware(
        URLRouter(websocket_urlpatterns),
    ),
})
