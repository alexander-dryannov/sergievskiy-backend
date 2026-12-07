"""
Фоновая обработка картинок праздников.

Оригинал сжимается до FEAST_IMAGE_WIDTH и сохраняется в WebP. Кроп не
делается: форма карточки (горизонтальная/вертикальная) — это оформление
на клиенте, поэтому одна и та же картинка должна подходить для обоих
вариантов. После успешной обработки оригинал удаляется.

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

from apps.feasts.models import Feast
from apps.gallery.storage import cleanup, download_to_temp, temp_workdir

logger = logging.getLogger(__name__)


def _config() -> dict:
    from django.conf import settings

    return {
        'width': int(getattr(settings, 'FEAST_IMAGE_WIDTH', 1600)),
        'quality': int(getattr(settings, 'FEAST_WEBP_QUALITY', 82)),
    }


def _to_webp(image, quality: int) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format='WEBP', quality=quality, method=4)
    return buffer.getvalue()


def _drop_original(feast: Feast) -> None:
    if feast.image_original:
        name = feast.image_original.name
        try:
            feast.image_original.delete(save=False)
        except OSError:
            logger.warning('Не удалось удалить оригинал картинки %s', name)
            return
        feast.image_original = None
        feast.save(update_fields=['image_original'])


@shared_task(bind=True, name='feasts.process_image', max_retries=2)
def process_image(self, feast_id: int) -> dict:
    """Конвертирует оригинал картинки в WebP, сохраняя пропорции."""
    feast = Feast.objects.filter(pk=feast_id).first()
    if feast is None:
        return {'id': feast_id, 'status': 'skipped'}

    if not feast.image_original:
        feast.image_status = Feast.ImageStatus.ERROR
        feast.save(update_fields=['image_status'])
        return {'id': feast_id, 'status': feast.image_status}

    feast.image_status = Feast.ImageStatus.PROCESSING
    feast.save(update_fields=['image_status'])

    workdir = temp_workdir(f'feast-image-{feast.pk}')
    try:
        from PIL import Image, ImageOps

        config = _config()
        source = download_to_temp(feast.image_original.name, workdir)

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
            feast.image_width, feast.image_height = img.size
            image_bytes = _to_webp(img, config['quality'])

        if feast.image:
            feast.image.delete(save=False)

        stem = Path(f'feasts/images/{feast.pk}').as_posix()
        feast.image.save(f'{stem}.webp', ContentFile(image_bytes), save=False)
        feast.image_status = Feast.ImageStatus.READY
        feast.updated_at = timezone.now()
        feast.save(update_fields=[
            'image', 'image_width', 'image_height',
            'image_status', 'updated_at',
        ])

        _drop_original(feast)
        return {'id': feast.pk, 'status': feast.image_status}

    except Exception as exc:  # noqa: BLE001 - задача не должна ронять воркер
        logger.exception('Обработка картинки %s не удалась', feast_id)
        feast.image_status = Feast.ImageStatus.ERROR
        feast.save(update_fields=['image_status'])

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1))
        return {'id': feast.pk, 'status': feast.image_status}

    finally:
        cleanup(workdir)


@shared_task(name='feasts.delete_feast_files')
def delete_feast_files(names: list[str]) -> int:
    """Чистит файлы удалённого праздника из хранилища."""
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
