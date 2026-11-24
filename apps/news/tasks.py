"""
Фоновая обработка обложек новостей.

Оригинал сжимается до NEWS_IMAGE_WIDTH, кадрируется по центру под 16:9
и сохраняется в WebP; дополнительно делается миниатюра NEWS_THUMB_WIDTH
для карточек ленты. После успешной обработки оригинал удаляется.

Хранилище — общее с галереей (filesystem или S3), поэтому заимствуем
помощники apps.gallery.storage.
"""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path

from celery import shared_task
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.gallery.storage import download_to_temp, temp_workdir, cleanup
from apps.news.models import NewsPost

logger = logging.getLogger(__name__)

# Единый стандарт сетки ленты.
ASPECT_W, ASPECT_H = 16, 9


def _config() -> dict:
    from django.conf import settings

    return {
        'width': int(getattr(settings, 'NEWS_IMAGE_WIDTH', 1600)),
        'thumb_width': int(getattr(settings, 'NEWS_THUMB_WIDTH', 640)),
        'quality': int(getattr(settings, 'NEWS_WEBP_QUALITY', 82)),
    }


def _crop_to_aspect(image):
    """Центральный кроп под 16:9: лишнее ровно обрезается с двух сторон."""
    from PIL import ImageOps

    target = ASPECT_W / ASPECT_H
    width, height = image.size
    current = width / height
    if abs(current - target) < 0.001:
        return image
    if current > target:
        # Слишком широкий — режем по бокам.
        new_width = int(round(height * target))
        left = (width - new_width) // 2
        return image.crop((left, 0, left + new_width, height))
    new_height = int(round(width / target))
    top = (height - new_height) // 2
    return image.crop((0, top, width, top + new_height))


def _to_webp(image, quality: int) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format='WEBP', quality=quality, method=4)
    return buffer.getvalue()


def _drop_original(post: NewsPost) -> None:
    if post.cover_original:
        name = post.cover_original.name
        try:
            post.cover_original.delete(save=False)
        except OSError:
            logger.warning('Не удалось удалить оригинал обложки %s', name)
            return
        post.cover_original = None
        post.save(update_fields=['cover_original'])


@shared_task(bind=True, name='news.process_cover', max_retries=2)
def process_cover(self, post_id: int) -> dict:
    """Конвертирует оригинал обложки в WebP 16:9 (полный размер + миниатюра)."""
    post = NewsPost.objects.filter(pk=post_id).first()
    if post is None:
        return {'id': post_id, 'status': 'skipped'}

    if not post.cover_original:
        post.cover_status = NewsPost.CoverStatus.ERROR
        post.save(update_fields=['cover_status'])
        return {'id': post_id, 'status': post.cover_status}

    post.cover_status = NewsPost.CoverStatus.PROCESSING
    post.save(update_fields=['cover_status'])

    workdir = temp_workdir(f'news-cover-{post.pk}')
    try:
        from PIL import Image, ImageOps

        config = _config()
        source = download_to_temp(post.cover_original.name, workdir)

        with Image.open(source) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ('RGB', 'RGBA'):
                img = img.convert('RGB')
            if img.width > config['width']:
                ratio = config['width'] / img.width
                img = img.resize(
                    (config['width'], int(round(img.height * ratio))),
                    Image.LANCZOS,
                )
            framed = _crop_to_aspect(img)

            thumb = framed.copy()
            if thumb.width > config['thumb_width']:
                thumb.thumbnail((config['thumb_width'], config['thumb_width']))

            post.cover_width, post.cover_height = framed.size
            full_bytes = _to_webp(framed, config['quality'])
            thumb_bytes = _to_webp(thumb, config['quality'])

        # Старые варианты заменяем новыми файлами.
        if post.cover:
            post.cover.delete(save=False)
        if post.cover_thumb:
            post.cover_thumb.delete(save=False)

        stem = Path(f'news/covers/{post.pk}').as_posix()
        post.cover.save(f'{stem}.webp', ContentFile(full_bytes), save=False)
        post.cover_thumb.save(
            f'news/thumbs/{post.pk}.webp', ContentFile(thumb_bytes), save=False
        )
        post.cover_status = NewsPost.CoverStatus.READY
        post.updated_at = timezone.now()
        post.save(update_fields=['cover', 'cover_thumb', 'cover_width', 'cover_height', 'cover_status', 'updated_at'])

        _drop_original(post)
        return {'id': post.pk, 'status': post.cover_status}

    except Exception as exc:  # noqa: BLE001 - задача не должна ронять воркер
        logger.exception('Обработка обложки %s не удалась', post_id)
        post.cover_status = NewsPost.CoverStatus.ERROR
        post.save(update_fields=['cover_status'])

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1))
        return {'id': post.pk, 'status': post.cover_status}

    finally:
        cleanup(workdir)


@shared_task(name='news.delete_post_files')
def delete_post_files(names: list[str]) -> int:
    """Чистит файлы удалённой публикации из хранилища (сироты не копятся)."""
    from apps.gallery.storage import gallery_storage

    deleted = 0
    for name in names:
        if not name:
            continue
        try:
            gallery_storage().delete(name)
            deleted += 1
        except OSError:
            logger.warning('Не удалось удалить файл %s', name)
    return deleted


@shared_task(name='news.replace_cover')
def replace_cover(post_id: int) -> dict:
    """Повторная постановка обложки в очередь (ошибка/перезагрузка)."""
    post = NewsPost.objects.filter(pk=post_id, cover_original__isnull=False).first()
    if post is None:
        return {'id': post_id, 'status': 'skipped'}
    process_cover.delay(post.pk)
    return {'id': post_id, 'status': 'queued'}
