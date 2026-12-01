"""
Фоновая обработка фотографий духовенства.

Оригинал сжимается до CLERGY_PHOTO_WIDTH, кадрируется по центру под 1:1
и сохраняется в WebP; дополнительно делается аватар CLERGY_AVATAR_SIZE
для карточек списка. После успешной обработки оригинал удаляется.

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
from apps.clergy.models import ClergyMember

logger = logging.getLogger(__name__)


def _config() -> dict:
    from django.conf import settings

    return {
        'width': int(getattr(settings, 'CLERGY_PHOTO_WIDTH', 600)),
        'avatar': int(getattr(settings, 'CLERGY_AVATAR_SIZE', 160)),
        'quality': int(getattr(settings, 'CLERGY_WEBP_QUALITY', 82)),
    }


def _crop_square(image):
    """Центральный кроп в квадрат: лишнее ровно обрезается с длинной стороны."""
    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    return image.crop((left, top, left + side, top + side))


# Соотношение сторон (w/h) для вертикального прямоугольника.
PORTRAIT_RATIO = 3 / 4


def _crop_to_shape(image, shape: str):
    """Центральный кроп под форму кадра.

    circle/square — квадрат 1:1; portrait — вертикальный прямоугольник 3:4.
    Клиент уже кадрирует фото под выбранную форму, поэтому этот кроп чаще
    всего no-op и служит защитой для прямой загрузки в Django-админке.
    """
    if shape != ClergyMember.PhotoShape.PORTRAIT:
        return _crop_square(image)

    width, height = image.size
    target_w = int(round(height * PORTRAIT_RATIO))
    if target_w >= width:
        # Кадр шире, чем нужно: обрезаем высоту по центру.
        target_h = int(round(width / PORTRAIT_RATIO))
        top = (height - target_h) // 2
        return image.crop((0, top, width, top + target_h))
    left = (width - target_w) // 2
    return image.crop((left, 0, left + target_w, height))


def _to_webp(image, quality: int) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format='WEBP', quality=quality, method=4)
    return buffer.getvalue()


def _drop_original(member: ClergyMember) -> None:
    if member.photo_original:
        name = member.photo_original.name
        try:
            member.photo_original.delete(save=False)
        except OSError:
            logger.warning('Не удалось удалить оригинал фото %s', name)
            return
        member.photo_original = None
        member.save(update_fields=['photo_original'])


@shared_task(bind=True, name='clergy.process_photo', max_retries=2)
def process_photo(self, member_id: int) -> dict:
    """Конвертирует оригинал фото в WebP под выбранную форму кадра."""
    member = ClergyMember.objects.filter(pk=member_id).first()
    if member is None:
        return {'id': member_id, 'status': 'skipped'}

    if not member.photo_original:
        member.photo_status = ClergyMember.PhotoStatus.ERROR
        member.save(update_fields=['photo_status'])
        return {'id': member_id, 'status': member.photo_status}

    member.photo_status = ClergyMember.PhotoStatus.PROCESSING
    member.save(update_fields=['photo_status'])

    workdir = temp_workdir(f'clergy-photo-{member.pk}')
    try:
        from PIL import Image, ImageOps

        config = _config()
        source = download_to_temp(member.photo_original.name, workdir)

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
            framed = _crop_to_shape(img, member.photo_shape)

            # Аватар для списка всегда квадратный (миниатюры круглые).
            avatar = _crop_square(framed)
            if avatar.width > config['avatar']:
                avatar.thumbnail((config['avatar'], config['avatar']))

            photo_bytes = _to_webp(framed, config['quality'])
            avatar_bytes = _to_webp(avatar, config['quality'])

        # Старые варианты заменяем новыми файлами.
        if member.photo:
            member.photo.delete(save=False)
        if member.photo_avatar:
            member.photo_avatar.delete(save=False)

        stem = f'clergy/photos/{member.pk}'
        member.photo.save(f'{stem}.webp', ContentFile(photo_bytes), save=False)
        member.photo_avatar.save(
            f'clergy/avatars/{member.pk}.webp',
            ContentFile(avatar_bytes),
            save=False,
        )
        member.photo_status = ClergyMember.PhotoStatus.READY
        member.updated_at = timezone.now()
        member.save(
            update_fields=[
                'photo', 'photo_avatar', 'photo_status', 'updated_at'
            ]
        )

        _drop_original(member)
        return {'id': member.pk, 'status': member.photo_status}

    except Exception as exc:  # noqa: BLE001 - задача не должна ронять воркер
        logger.exception('Обработка фото %s не удалась', member_id)
        member.photo_status = ClergyMember.PhotoStatus.ERROR
        member.save(update_fields=['photo_status'])

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1))
        return {'id': member.pk, 'status': member.photo_status}

    finally:
        cleanup(workdir)


@shared_task(name='clergy.delete_member_files')
def delete_member_files(names: list[str]) -> int:
    """Чистит файлы удалённого священнослужителя из хранилища."""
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


@shared_task(name='clergy.replace_photo')
def replace_photo(member_id: int) -> dict:
    """Повторная постановка фото в очередь (ошибка/перезагрузка)."""
    member = ClergyMember.objects.filter(
        pk=member_id, photo_original__isnull=False
    ).first()
    if member is None:
        return {'id': member_id, 'status': 'skipped'}
    process_photo.delay(member.pk)
    return {'id': member_id, 'status': 'queued'}
