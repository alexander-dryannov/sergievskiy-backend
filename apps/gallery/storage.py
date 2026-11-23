"""
Обёртка над хранилищем файлов галереи.

По умолчанию используется штатное хранилище Django (FileSystemStorage,
каталог MEDIA_ROOT). Если в окружении включён режим S3, тот же код работает
с MinIO / AWS S3 через django-storages — смена бэкенда не затрагивает
модели и задачи обработки.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage


def gallery_storage():
    """Хранилище, в котором лежат файлы галереи."""
    return default_storage


def storage_url(name: str) -> str:
    """Публичный URL файла в хранилище (пустая строка, если имени нет)."""
    if not name:
        return ''
    return gallery_storage().url(name)


def save_file(name: str, path: Path) -> str:
    """Загружает файл с диска в хранилище, возвращает его имя."""
    storage = gallery_storage()
    if storage.exists(name):
        storage.delete(name)
    with path.open('rb') as handle:
        return storage.save(name, handle)


def save_bytes(name: str, content: bytes) -> str:
    """Загружает готовое содержимое в хранилище, возвращает имя файла."""
    storage = gallery_storage()
    if storage.exists(name):
        storage.delete(name)
    return storage.save(name, ContentFile(content))


def upload_tree(local_dir: Path, prefix: str) -> list[str]:
    """
    Загружает весь каталог (например, нарезанное HLS-видео) в хранилище.

    Возвращает список имён файлов. Сегменты HLS — это много мелких файлов,
    поэтому их удобнее писать пакетом, а не по одному через FileField.
    """
    saved: list[str] = []
    for file in sorted(local_dir.rglob('*')):
        if not file.is_file():
            continue
        relative = file.relative_to(local_dir).as_posix()
        saved.append(save_file(f'{prefix}/{relative}', file))
    return saved


def delete_path(prefix: str) -> None:
    """Удаляет каталог результатов обработки (для S3 — все файлы с префиксом)."""
    storage = gallery_storage()
    try:
        names, _ = storage.listdir(prefix)
    except (FileNotFoundError, OSError):
        names = []
    for name in names:
        try:
            storage.delete(f'{prefix}/{name}')
        except OSError:
            # Файл мог уже удалиться — не считаем это ошибкой обработки.
            continue


def read_bytes(name: str) -> bytes:
    """Читает файл из хранилища целиком (для оригиналов небольшого размера)."""
    with gallery_storage().open(name, 'rb') as handle:
        return handle.read()


def download_to_temp(name: str, workdir: Path) -> Path:
    """
    Копирует файл из хранилища во временный каталог.

    FFmpeg требует обычный путь на диске, поэтому видео всегда скачивается
    локально — так код одинаково работает и с диском, и с S3.
    """
    target = workdir / Path(name).name
    storage = gallery_storage()
    with storage.open(name, 'rb') as src, target.open('wb') as dst:
        shutil.copyfileobj(src, dst)
    return target


def temp_workdir(subject: str) -> Path:
    """Создаёт временный каталог для работы ffmpeg/Pillow."""
    root = Path(tempfile.mkdtemp(prefix=f'gallery-{subject}-'))
    return root


def cleanup(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def storage_is_s3() -> bool:
    """Признак S3-бэкенда — нужен для настроек ffmpeg и раздачи сегментов."""
    return 'storages' in type(gallery_storage()).__module__


def max_upload_bytes() -> int:
    return int(getattr(settings, 'GALLERY_MAX_UPLOAD_MB', 200)) * 1024 * 1024


def image_config() -> dict:
    """Размеры и качество генерируемых вариантов изображений."""
    return {
        'full': int(getattr(settings, 'GALLERY_IMAGE_FULL_SIZE', 1600)),
        'thumb': int(getattr(settings, 'GALLERY_IMAGE_THUMB_SIZE', 480)),
        'quality': int(getattr(settings, 'GALLERY_WEBP_QUALITY', 82)),
    }


def video_config() -> dict:
    """Параметры нарезки видео для стриминга."""
    return {
        'segment_seconds': int(
            getattr(settings, 'GALLERY_HLS_SEGMENT_SECONDS', 6)
        ),
        'max_height': int(getattr(settings, 'GALLERY_VIDEO_MAX_HEIGHT', 720)),
        'video_bitrate': os.getenv('GALLERY_VIDEO_BITRATE', '1200k'),
        'audio_bitrate': os.getenv('GALLERY_AUDIO_BITRATE', '96k'),
        'webm': bool(getattr(settings, 'GALLERY_VIDEO_WEBM', True)),
    }
