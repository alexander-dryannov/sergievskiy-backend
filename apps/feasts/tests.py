"""
Тесты раздела «Праздники».

Запуск с изолированными настройками (SQLite in-memory, in-memory канал-слой):
    DJANGO_SETTINGS_MODULE=config.settings_test uv run python manage.py test apps.feasts
"""

import shutil
import tempfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import User
from apps.feasts.models import Feast
from apps.feasts.tasks import process_image


class FeastApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email='admin@church.ru', password='x', first_name='Андрей',
            role=User.Role.ADMIN,
        )
        cls.reader = User.objects.create_user(
            email='petr@church.ru', password='x', first_name='Пётр',
        )
        today = timezone.localdate()
        cls.active = Feast.objects.create(
            title='Престольный праздник',
            kind=Feast.Kind.FEAST,
            importance=Feast.Importance.PATRONAL,
            priority=10,
            is_published=True,
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=2),
        )
        cls.saint = Feast.objects.create(
            title='День святого',
            kind=Feast.Kind.SAINT,
            is_published=True,
            start_date=today,
            end_date=today,
        )
        cls.past = Feast.objects.create(
            title='Прошедший праздник',
            is_published=True,
            start_date=today - timedelta(days=10),
            end_date=today - timedelta(days=5),
        )
        cls.future = Feast.objects.create(
            title='Будущий праздник',
            is_published=True,
            start_date=today + timedelta(days=5),
            end_date=today + timedelta(days=5),
        )
        cls.draft = Feast.objects.create(
            title='Черновик',
            is_published=False,
            start_date=today,
            end_date=today,
        )

    def test_current_returns_only_active_published(self):
        response = self.client.get('/api/feasts/current/')
        self.assertEqual(response.status_code, 200)
        titles = [item['title'] for item in response.json()]
        # Приоритет выше — карточка идёт первой.
        self.assertEqual(titles, ['Престольный праздник', 'День святого'])

    def test_current_excludes_drafts_and_expired(self):
        titles = [
            item['title']
            for item in self.client.get('/api/feasts/current/').json()
        ]
        self.assertNotIn('Прошедший праздник', titles)
        self.assertNotIn('Будущий праздник', titles)
        self.assertNotIn('Черновик', titles)

    def test_anonymous_cannot_create(self):
        response = self.client.post('/api/feasts/', {'title': 'Новый'})
        self.assertEqual(response.status_code, 401)

    def test_regular_user_cannot_create(self):
        self.client.force_authenticate(self.reader)
        response = self.client.post('/api/feasts/', {'title': 'От прихожан'})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_without_end_date(self):
        self.client.force_authenticate(self.admin)
        today = timezone.localdate().isoformat()
        response = self.client.post('/api/feasts/', {
            'title': 'Однодневный праздник',
            'kind': 'feast',
            'start_date': today,
            'is_published': 'true',
        })
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['end_date'], data['start_date'])
        self.assertEqual(data['duration_days'], 1)
        # Положение картинки по умолчанию: слева на главной, сверху на странице.
        self.assertEqual(data['image_position'], 'left')
        self.assertEqual(data['page_image_position'], 'top')

    def test_image_positions_saved(self):
        self.client.force_authenticate(self.admin)
        today = timezone.localdate().isoformat()
        response = self.client.post('/api/feasts/', {
            'title': 'С позицией картинки',
            'start_date': today,
            'image_position': 'right',
            'page_image_position': 'left',
        })
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['image_position'], 'right')
        self.assertEqual(data['page_image_position'], 'left')

        # Правка только положения не сбрасывает остальные поля.
        updated = self.client.patch(
            f"/api/feasts/{data['id']}/",
            {'page_image_position': 'top'},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()['image_position'], 'right')
        self.assertEqual(updated.json()['page_image_position'], 'top')

    def test_end_before_start_rejected(self):
        self.client.force_authenticate(self.admin)
        today = timezone.localdate()
        response = self.client.post('/api/feasts/', {
            'title': 'Сломанные даты',
            'start_date': today.isoformat(),
            'end_date': (today - timedelta(days=1)).isoformat(),
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn('end_date', response.json())

    def test_xss_sanitized_on_create(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post('/api/feasts/', {
            'title': 'Чистый праздник',
            'body': '<p>ок</p><script>alert(1)</script>',
            'start_date': timezone.localdate().isoformat(),
        })
        self.assertEqual(response.status_code, 201)
        feast = Feast.objects.get(pk=response.json()['id'])
        self.assertNotIn('script', feast.body)

    def test_public_does_not_see_draft_detail(self):
        response = self.client.get(f'/api/feasts/{self.draft.pk}/')
        self.assertEqual(response.status_code, 404)

    def test_admin_list_contains_drafts(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get('/api/feasts/')
        titles = [item['title'] for item in response.json()['results']]
        self.assertIn('Черновик', titles)

    def test_suggestions_require_admin(self):
        anonymous = self.client.get('/api/feasts/suggestions/')
        self.assertIn(anonymous.status_code, (401, 403))

        self.client.force_authenticate(self.reader)
        reader = self.client.get('/api/feasts/suggestions/')
        self.assertEqual(reader.status_code, 403)

    def test_suggestion_shifts_date_and_adds_window(self):
        today = timezone.localdate()
        last_start = today - timedelta(days=30)
        last_end = last_start + timedelta(days=2)
        Feast.objects.create(
            title='Пасха',
            start_date=last_start,
            end_date=last_end,
            is_published=True,
        )
        self.client.force_authenticate(self.admin)
        response = self.client.get('/api/feasts/suggestions/')
        self.assertEqual(response.status_code, 200)
        item = next(
            suggestion for suggestion in response.json()
            if suggestion['title'] == 'Пасха'
        )

        expected_start = last_start.replace(year=last_start.year + 1)
        self.assertEqual(item['last_start_date'], last_start.isoformat())
        self.assertEqual(item['duration_days'], 3)
        self.assertEqual(item['suggested_start_date'], expected_start.isoformat())
        self.assertEqual(
            item['suggested_end_date'],
            (expected_start + timedelta(days=2)).isoformat(),
        )
        self.assertEqual(
            item['window_start'],
            (expected_start - timedelta(days=15)).isoformat(),
        )
        self.assertEqual(
            item['window_end'],
            (expected_start + timedelta(days=15)).isoformat(),
        )


class FeastImageProcessingTests(TestCase):
    """Celery-задача: WebP без кропа (форма — только оформление)."""

    MEDIA_ROOT = tempfile.mkdtemp(prefix='feasts-test-')

    def tearDown(self):
        root = Path(self.MEDIA_ROOT)
        for child in root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    @override_settings(MEDIA_ROOT=MEDIA_ROOT)
    def test_image_converted_to_webp_and_keeps_aspect(self):
        from PIL import Image

        buffer = BytesIO()
        Image.new('RGB', (1200, 800), (120, 90, 60)).save(
            buffer, format='JPEG', quality=95
        )

        feast = Feast.objects.create(
            title='С картинкой',
            start_date=timezone.localdate(),
        )
        feast.image_original.save(
            'test.jpg', ContentFile(buffer.getvalue()), save=False
        )
        feast.save()

        result = process_image(feast.pk)
        self.assertEqual(result['status'], 'ready')

        feast.refresh_from_db()
        self.assertIsNotNone(feast.image)
        self.assertEqual(feast.image_status, Feast.ImageStatus.READY)
        self.assertAlmostEqual(
            feast.image_width / feast.image_height, 1200 / 800, delta=0.01
        )
        self.assertFalse(bool(feast.image_original))

        with Image.open(feast.image.path) as image:
            self.assertEqual(image.format, 'WEBP')
