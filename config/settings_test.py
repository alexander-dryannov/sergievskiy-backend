"""
Настройки для автотестов: SQLite вместо PostgreSQL и in-memory канал-слой
вместо Redis — тесты идут без внешних сервисов.
"""

from config.settings import *  # noqa: F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

CHANNEL_LAYERS = {
    'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'},
}

# Celery в тестах выполняется синхронно, если задача вызывается.
CELERY_TASK_ALWAYS_EAGER = True
