# Бэкенд сайта «Сергиевский храм»

REST API и WebSocket-уведомления для сайта храма: расписание богослужений,
галерея (фото/видео с обработкой), новости с модерацией комментариев, раздел
«Духовенство».

## Стек

| Компонент | Версия / назначение |
| --- | --- |
| Python | 3.14 |
| Django + DRF | 6.1 / 3.18 |
| Django Channels + daphne | HTTP и WebSocket в одном ASGI-сервере |
| Celery + Redis | обработка медиа (webp, HLS-видео) |
| PostgreSQL | основная БД |
| nginx | единая точка входа: SPA, `/api/`, `/ws/`, `/media/`, `/django-admin/` |

## Структура репозитория

```
sergievskiy/
├── backend/                 # этот репозиторий
│   ├── apps/                # Django-приложения (core, users, schedule, gallery, news, clergy, contacts)
│   ├── config/              # settings, urls, asgi, celery
│   ├── deploy/
│   │   ├── docker-compose.yaml       # dev-стек: db, redis, backend, celery, front, nginx, minio
│   │   ├── docker-compose.prod.yaml  # production-стек (наружу только nginx)
│   │   └── nginx.conf                # конфиг gateway-nginx (общий для обоих стеков)
│   ├── Dockerfile           # образ backend (daphne/runserver)
│   ├── Dockerfile.celery    # образ celery-воркера
│   └── .env.example         # шаблон переменных окружения
└── front/                   # Quasar (Vue 3) SPA, собирается в отдельный образ
```

## Требования

- Docker и Docker Compose v2+ (проверено на v5.7.0)
- Для локальной разработки без Docker: Python 3.14, [uv](https://docs.astral.sh/uv/),
  PostgreSQL, Redis, Node 22.12+/24+/26+ и pnpm (для фронтенда)

## Запуск проекта (Docker, полный стек)

Все команды выполняются из каталога `backend`.

### 1. Переменные окружения

```bash
cp .env.example .env
```

Минимум, что стоит поменять для чего-то, кроме локальной машины:
`DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS`, пароли Postgres.

### 2. Собрать образ фронтенда

Фронт не собирается из compose-файла бэкенда — его образ готовится отдельно
и запускается по имени:

```bash
docker build -t sergievskiy-front ../front
```

Пересобирать нужно после каждого изменения кода фронта.

### 3. Поднять стек

```bash
docker compose --env-file .env -f deploy/docker-compose.yaml up -d --build
```

`--env-file .env` обязателен: compose по умолчанию ищет `.env` рядом с
compose-файлом (то есть в `deploy/`), а он лежит в корне `backend/`.

Что произойдёт: соберутся образы `backend` и `celery`, применятся миграции
(`migrate` в команде сервиса `backend`), поднимутся Postgres, Redis, nginx
и фронт.

### 4. Открыть сайт

- Сайт: <http://localhost>
- Django admin: <http://localhost/django-admin/>
- API: <http://localhost/api/>

Суперпользователь создаётся так:

```bash
docker compose --env-file .env -f deploy/docker-compose.yaml \
  exec backend python manage.py createsuperuser
```

### Полезные команды

```bash
# логи
docker compose --env-file .env -f deploy/docker-compose.yaml logs -f backend

# миграции и shell
docker compose --env-file .env -f deploy/docker-compose.yaml exec backend python manage.py migrate
docker compose --env-file .env -f deploy/docker-compose.yaml exec backend python manage.py shell

# остановить / остановить с удалением volume'ов (БД и медиа)
docker compose --env-file .env -f deploy/docker-compose.yaml down
docker compose --env-file .env -f deploy/docker-compose.yaml down -v
```

## Запуск в production

```bash
cd backend
cp .env.example .env          # на сервере: свой SECRET_KEY, домен в ALLOWED_HOSTS, пароль БД
docker build -t sergievskiy-front ../front
docker compose --env-file .env -f deploy/docker-compose.prod.yaml up -d --build
```

Отличия от dev-стека:

| | `docker-compose.yaml` | `docker-compose.prod.yaml` |
| --- | --- | --- |
| Наружу опубликовано | порт 80 (nginx) | только порт 80 (nginx) |
| Backend | `runserver` | `daphne config.asgi:application` |
| Миграции | при старте | при старте, затем `collectstatic` |
| Статика | отдаёт backend | nginx из volume `static` (`/var/www/static`) |
| Redis | без персистентности | AOF, volume `redisdata` |
| `DJANGO_DEBUG` | из `.env` | принудительно `False` |
| MinIO (профиль `s3`) | порты 9000/9001 наружу | только внутри сети |
| Логи контейнеров | без ограничений | json-file, 3 × 10 МБ |
| Рестарт | `unless-stopped` | `always` |

`db`, `redis`, `backend`, `celery`, `front` в production не публикуют порты —
доступ к ним есть только из docker-сети. У `backend` и `nginx` есть
healthcheck'и, поэтому nginx стартует уже после того, как API начнёт отвечать.

Оба compose-файла используют одно имя проекта (`sergievskiy`), поэтому
занимают одни и те же volume'ы и не могут работать одновременно. Перед
переключением между стеками:

```bash
docker compose --env-file .env -f deploy/docker-compose.yaml down
```

Для HTTPS раскомментируйте порт `443` у `nginx` в prod-файле, смонтируйте
сертификаты и добавьте `listen 443 ssl` в `deploy/nginx.conf`.

## Локальная разработка без Docker

Нужны запущенные PostgreSQL и Redis. В `.env` замените `POSTGRES_HOST=db`
на `POSTGRES_HOST=localhost`, `REDIS_URL`/`CELERY_*`/`CHANNELS_REDIS_URL` —
на `redis://localhost:6379/N`.

```bash
# зависимости
uv sync

# схема БД и статика
uv run python manage.py migrate
uv run python manage.py collectstatic --noinput

# API на http://localhost:8000 (runserver с daphne обслуживает и WebSocket)
uv run python manage.py runserver 0.0.0.0:8000

# воркер обработки медиа — во втором терминале
uv run celery -A config worker --loglevel=info --concurrency=2
```

Фронтенд отдельно:

```bash
cd ../front
pnpm install
pnpm dev          # http://localhost:9000, проксирует /api, /media, /ws на :8000
```

Если фронт нужен против стека в Docker, опубликуйте порт бэкенда — добавьте
сервису `backend` в `deploy/docker-compose.yaml`:

```yaml
    ports:
      - "8000:8000"
```

## Переменные окружения

Полный список — в `.env.example`. Основные группы:

| Переменная | Назначение |
| --- | --- |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | настройки Django |
| `POSTGRES_DB/USER/PASSWORD/HOST/PORT` | подключение к Postgres |
| `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | брокер и результаты Celery |
| `CHANNELS_REDIS_URL` | канал-слой Channels (WebSocket) |
| `JWT_ACCESS_TOKEN_LIFETIME_MINUTES`, `JWT_REFRESH_TOKEN_LIFETIME_DAYS` | время жизни токенов |
| `GALLERY_STORAGE`, `GALLERY_MAX_UPLOAD_MB`, `GALLERY_IMAGE_*`, `GALLERY_VIDEO_*` | галерея и обработка медиа |
| `NEWS_*` | размеры изображений и лимиты раздела «Новости» |
| `CLERGY_*` | размеры фото и лимиты раздела «Духовенство» |

### Хранилище медиа

По умолчанию (`GALLERY_STORAGE=filesystem`) файлы лежат в `MEDIA_ROOT`
(`/app/media` в контейнере) — это общий volume `media`, который nginx
раздаёт по `/media/` с поддержкой Range-запросов (нужно для перемотки видео).

Для S3-совместимого хранилища поставьте `GALLERY_STORAGE=s3`, заполните
`AWS_*` переменные и поднимите MinIO профилем `s3`:

```bash
docker compose --env-file .env -f deploy/docker-compose.yaml --profile s3 up -d
```

MinIO в dev-стеке: API на <http://localhost:9000>, консоль на <http://localhost:9001>.
В prod-стеке порты MinIO наружу не публикуются — backend ходит на
`http://minio:9000` внутри docker-сети.

## API

| Префикс | Приложение |
| --- | --- |
| `/api/` | пользователи и аутентификация (JWT) |
| `/api/auth/refresh/` | обновление access-токена |
| `/api/schedule/` | расписание богослужений |
| `/api/gallery/` | галерея |
| `/api/news/` | новости и комментарии |
| `/api/clergy/` | духовенство |
| `/api/contacts/` | контакты храма (singleton) |

WebSocket-уведомления модерации новостей: `/ws/notifications/` (JWT
передаётся в query-параметре, см. `apps/news/middleware.py`).

## Тесты

Тесты не требуют внешних сервисов: `config/settings_test.py` подменяет
Postgres на SQLite в памяти, Redis — на in-memory канал-слой, а Celery
выполняет задачи синхронно.

```bash
uv run python manage.py test --settings=config.settings_test
```

## Сборка образов вручную

```bash
# API/ASGI
docker build -t sergievskiy-backend .
# celery-воркер
docker build -f Dockerfile.celery -t sergievskiy-celery .
# SPA
docker build -t sergievskiy-front ../front
```

`deploy/` исключён через `.dockerignore` и в образы не попадает.
