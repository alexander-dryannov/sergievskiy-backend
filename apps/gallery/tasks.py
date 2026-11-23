"""
Фоновая обработка файлов галереи.

Изображения: Pillow → WebP (полный размер + миниатюра), поворот по параметру
из фронтенда. Видео: FFmpeg → HLS-чанки для стриминга, WebM-копия и превью.

Оригинал удаляется из хранилища только после успешной обработки, поэтому
при ошибке файл можно переработать повторно.
"""

from __future__ import annotations

import json
import logging
import shlex
import subprocess
from pathlib import Path

from celery import shared_task
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.gallery import storage as store
from apps.gallery.models import GalleryItem

logger = logging.getLogger(__name__)

# Поворот из фронтенда разрешён только прямыми углами.
ALLOWED_ROTATIONS = (0, 90, 180, 270)


def _mark(item: GalleryItem, status: str, error: str = '') -> None:
    item.status = status
    item.error_message = error
    item.updated_at = timezone.now()
    item.save(update_fields=['status', 'error_message', 'updated_at'])


def _drop_original(item: GalleryItem) -> None:
    """Промежуточное хранилище чистим после успешной обработки."""
    if item.original:
        name = item.original.name
        try:
            item.original.delete(save=False)
        except OSError:
            logger.warning('Не удалось удалить оригинал %s', name)
            return
        item.original = None
        item.save(update_fields=['original'])


# --- Изображения ---


def _process_image(item: GalleryItem, source: Path) -> None:
    from PIL import Image, ImageOps

    config = store.image_config()

    with Image.open(source) as img:
        # EXIF-ориентация применяется первой, затем ручной поворот от пользователя.
        img = ImageOps.exif_transpose(img)
        if item.rotation in ALLOWED_ROTATIONS and item.rotation:
            img = img.rotate(-item.rotation, expand=True)
        else:
            item.rotation = 0

        if img.mode not in ('RGB', 'RGBA'):
            img = img.convert('RGB')

        full = img.copy()
        full.thumbnail((config['full'], config['full']), Image.LANCZOS)
        thumb = img.copy()
        thumb.thumbnail((config['thumb'], config['thumb']), Image.LANCZOS)

        item.width, item.height = full.size
        full_bytes = _to_webp(full, config['quality'])
        thumb_bytes = _to_webp(thumb, config['quality'])

    stem = f'gallery/images/{item.album_id}/{item.pk}'
    item.image.save(f'{stem}-full.webp', ContentFile(full_bytes), save=False)
    item.thumbnail.save(f'{stem}-thumb.webp', ContentFile(thumb_bytes), save=False)


def _to_webp(image, quality: int) -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    image.save(buffer, format='WEBP', quality=quality, method=4)
    return buffer.getvalue()


# --- Видео ---


class FFmpegError(RuntimeError):
    """FFmpeg/ffprobe завершились с ошибкой."""


def _run(cmd: list[str], cwd: Path | None = None) -> str:
    process = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
    )
    if process.returncode != 0:
        tail = (process.stderr or process.stdout or '')[-2000:]
        raise FFmpegError(
            f'{cmd[0]} завершился с кодом {process.returncode}: {tail}'
        )
    return process.stdout


def _probe_duration(source: Path) -> float | None:
    try:
        out = _run([
            'ffprobe', '-v', 'error',
            '-show_entries', 'format=duration',
            '-of', 'json',
            str(source),
        ])
        data = json.loads(out or '{}')
        return float(data['format']['duration'])
    except (FFmpegError, ValueError, KeyError, TypeError):
        return None


def _scale_filter(height: int) -> str:
    """Масштаб не больше height и только для видео шире этого размера."""
    return f"scale=-2:'min(ih,{height})'"


def _process_video(item: GalleryItem, source: Path, workdir: Path) -> None:
    config = store.video_config()

    item.duration = _probe_duration(source)

    hls_dir = workdir / 'hls'
    hls_dir.mkdir(parents=True, exist_ok=True)

    # VOD-плейлист с фиксированными сегментами: браузер докачивает
    # видео чанками, а не файл целиком.
    _run([
        'ffmpeg', '-hide_banner', '-loglevel', 'error', '-y',
        '-i', str(source),
        '-vf', _scale_filter(config['max_height']),
        '-c:v', 'libx264', '-preset', 'veryfast', '-profile:v', 'high',
        '-pix_fmt', 'yuv420p', '-sc_threshold', '0',
        '-g', str(config['segment_seconds'] * 30),
        '-c:a', 'aac', '-b:a', config['audio_bitrate'], '-ac', '2',
        '-f', 'hls',
        '-hls_time', str(config['segment_seconds']),
        '-hls_playlist_type', 'vod',
        '-hls_segment_filename', 'seg_%03d.ts',
        'index.m3u8',
    ], cwd=hls_dir)

    prefix = f'gallery/hls/{item.album_id}/{item.pk}'
    store.upload_tree(hls_dir, prefix)
    item.hls_prefix = prefix
    item.hls_manifest = f'{prefix}/index.m3u8'

    # Кадр для постера берём из начала видео (или с 1-й секунды для длинных).
    poster = workdir / 'poster.jpg'
    seek = min(1.0, (item.duration or 1.0) / 4)
    _run([
        'ffmpeg', '-hide_banner', '-loglevel', 'error', '-y',
        '-ss', f'{seek:.2f}', '-i', str(source),
        '-frames:v', '1',
        '-vf', _scale_filter(config['max_height']),
        str(poster),
    ])
    if poster.exists():
        from PIL import Image

        with Image.open(poster) as img:
            img.thumbnail((config['max_height'] * 2, config['max_height'] * 2))
            item.poster.save(
                f'gallery/posters/{item.album_id}/{item.pk}.webp',
                ContentFile(_to_webp(img.convert('RGB'), 80)),
                save=False,
            )
            item.width, item.height = img.size

    if config['webm']:
        webm = workdir / 'source.webm'
        _run([
            'ffmpeg', '-hide_banner', '-loglevel', 'error', '-y',
            '-i', str(source),
            '-vf', _scale_filter(config['max_height']),
            '-c:v', 'libvpx-vp9', '-b:v', config['video_bitrate'],
            '-row-mt', '1', '-cpu-used', '4',
            '-c:a', 'libopus', '-b:a', config['audio_bitrate'],
            '-auto-alt-ref', '0',
            str(webm),
        ])
        if webm.exists():
            item.video_source.save(
                f'gallery/videos/{item.album_id}/{item.pk}.webm',
                webm.open('rb'),
                save=False,
            )

    item.save()


# --- Диспетчер задач ---


@shared_task(bind=True, name='gallery.process_item', max_retries=2)
def process_item(self, item_id: int) -> dict:
    """Обрабатывает один файл галереи; ошибка одного файла не ломает очередь."""
    item = GalleryItem.objects.filter(pk=item_id).first()
    if item is None:
        return {'id': item_id, 'status': 'skipped'}

    if not item.original:
        _mark(item, GalleryItem.Status.ERROR, 'Оригинал файла не найден в хранилище.')
        return {'id': item_id, 'status': item.status}

    _mark(item, GalleryItem.Status.PROCESSING)

    workdir = store.temp_workdir(f'item-{item.pk}')
    try:
        source = store.download_to_temp(item.original.name, workdir)

        if item.kind == GalleryItem.Kind.IMAGE:
            _process_image(item, source)
        else:
            _process_video(item, source, workdir)

        item.save()
        _mark(item, GalleryItem.Status.READY)
        _drop_original(item)
        return {'id': item.pk, 'status': item.status}

    except Exception as exc:  # noqa: BLE001 - задача не должна ронять воркер
        logger.exception('Обработка файла %s не удалась', item_id)
        _mark(item, GalleryItem.Status.ERROR, str(exc)[:2000])

        if self.request.retries < self.max_retries:
            # Транзитные ошибки хранилища/ffmpeg: пробуем ещё раз.
            raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1))
        return {'id': item.pk, 'status': item.status}

    finally:
        store.cleanup(workdir)


@shared_task(name='gallery.process_album_pending')
def process_album_pending(album_id: int) -> int:
    """Разбирает очередь необработанных файлов альбома (для дозагрузки)."""
    pending = list(
        GalleryItem.objects.filter(
            album_id=album_id,
            status__in=[GalleryItem.Status.PENDING, GalleryItem.Status.ERROR],
        ).values_list('id', flat=True)
    )
    for item_id in pending:
        process_item.delay(item_id)
    return len(pending)


@shared_task(name='gallery.delete_item_files')
def delete_item_files(
    album_id: int,
    item_id: int,
    names: list[str],
    hls_prefix: str = '',
) -> int:
    """
    Удаляет файлы обработанного элемента из хранилища.

    Сигнал post_delete не подходит: при каскадном удалении альбома записи уже
    нет, а файлы остаются. Поэтому очисткой занимается задача, которой фронт
    сообщает список имён до удаления записи.
    """
    deleted = 0
    for name in names:
        if not name:
            continue
        try:
            store.gallery_storage().delete(name)
            deleted += 1
        except OSError:
            logger.warning('Не удалось удалить файл %s', name)

    if hls_prefix:
        store.delete_path(hls_prefix)
        deleted += 1

    return deleted


@shared_task(name='gallery.reprocess_image')
def reprocess_image(item_id: int, rotation: int) -> dict:
    """Поворачивает изображение: оригинал уже удалён, меняем только варианты."""
    item = GalleryItem.objects.filter(
        pk=item_id, kind=GalleryItem.Kind.IMAGE
    ).first()
    if item is None:
        return {'id': item_id, 'status': 'skipped'}

    source_name = item.image.name if item.image else ''
    if not source_name:
        return {'id': item_id, 'status': 'skipped'}

    workdir = store.temp_workdir(f'rotate-{item.pk}')
    try:
        from PIL import Image

        local = store.download_to_temp(source_name, workdir)
        with Image.open(local) as img:
            rotated = img.rotate(-rotation, expand=True)
            config = store.image_config()

            full = rotated.copy()
            full.thumbnail((config['full'], config['full']), Image.LANCZOS)
            thumb = rotated.copy()
            thumb.thumbnail((config['thumb'], config['thumb']), Image.LANCZOS)

            item.width, item.height = full.size
            item.rotation = rotation
            if item.image:
                item.image.delete(save=False)
            if item.thumbnail:
                item.thumbnail.delete(save=False)

            stem = f'gallery/images/{item.album_id}/{item.pk}'
            item.image.save(
                f'{stem}-full.webp', ContentFile(_to_webp(full, config['quality'])),
                save=False,
            )
            item.thumbnail.save(
                f'{stem}-thumb.webp', ContentFile(_to_webp(thumb, config['quality'])),
                save=False,
            )
        item.save()
        return {'id': item.pk, 'status': item.status}
    finally:
        store.cleanup(workdir)


def queue_item(item: GalleryItem) -> None:
    """Ставит файл в очередь на обработку сразу после загрузки."""
    process_item.delay(item.pk)


def format_command(cmd: list[str]) -> str:
    """Для логов и отладки: команда в виде одной строки."""
    return shlex.join(cmd)
