"""
Тесты раздела «Новости».

Запуск с изолированными настройками (SQLite in-memory, in-memory канал-слой):
    DJANGO_SETTINGS_MODULE=config.settings_test uv run python manage.py test apps.news
"""

import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.core.models import User
from apps.news.consumers import AdminNotificationsConsumer
from apps.news.middleware import get_user
from apps.news.models import NewsComment, NewsPost
from apps.news.notifications import ADMIN_GROUP, publish_admin_event
from apps.news.profanity import contains_profanity
from apps.news.sanitize import sanitize_html
from apps.news.tasks import process_cover


class ProfanityFilterTests(TestCase):
    def test_detects_mat_and_derivatives(self):
        for text in (
            'Пошёл на хуй',
            'ХУЙЛО',
            'за*ебали звонить',
            'пиздец колокола',
            'уебище нерусское',
            'отъебись',
            'Bлядь',
            'хуевый звонарь',
        ):
            self.assertTrue(contains_profanity(text), text)

    def test_clean_text_passes(self):
        for text in (
            'Христос воскресе! Престольный праздник прошёл чудесно.',
            'Херувимы на иконостасе позолочены.',
            'Паломники съезжаются из Херсона и Екатеринбурга.',
            'Дети любили звон: ребятам разрешали звонить.',
            'Небо ясное, убить время за чтением Псалтири полезно.',
            'web-сайт прихода обновлён.',
        ):
            self.assertFalse(contains_profanity(text), text)


class SanitizerTests(TestCase):
    def test_strips_executable_markup(self):
        clean = sanitize_html(
            '<p>текст</p><script>evil()</script>'
            '<a href="javascript:evil()">ссылка</a>'
            '<img src=x onerror="evil()">'
            '<a href="https://church.ru" onclick="evil()">храм</a>'
        )
        self.assertIn('<p>текст</p>', clean)
        self.assertNotIn('script', clean)
        self.assertNotIn('javascript:', clean)
        self.assertNotIn('onerror', clean)
        self.assertNotIn('onclick', clean)
        self.assertIn('rel="noopener noreferrer"', clean)

    def test_only_minimal_toolbar_tags_survive(self):
        """Whitelist повторяет минимальный тулбар: жирный, курсив, списки, ссылки."""
        clean = sanitize_html(
            '<p>абзац</p><b>жирный</b><i>курсив</i>'
            '<ul><li>пункт</li></ul><ol><li>раз</li></ol>'
            '<u>подчёркнутый</u><s>зачёркнутый</s>'
            '<blockquote>цитата</blockquote><h3>заголовок</h3>'
        )
        for tag in ('<b>', '<i>', '<ul>', '<ol>', '<li>'):
            self.assertIn(tag, clean)
        # Тегов вне минимального набора в разметке быть не должно,
        # а их текст остаётся как обычный текст.
        for tag in ('<u>', '<s>', '<blockquote>', '<h3>'):
            self.assertNotIn(tag, clean)
        self.assertIn('подчёркнутый', clean)
        self.assertIn('цитата', clean)


class NewsApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email='admin@church.ru', password='x', first_name='Андрей',
            role=User.Role.ADMIN,
        )
        cls.reader = User.objects.create_user(
            email='petr@church.ru', password='x', first_name='Пётр',
        )
        cls.published = NewsPost.objects.create(
            title='Праздник', is_published=True, author=cls.admin,
        )
        cls.draft = NewsPost.objects.create(
            title='Черновик', is_published=False, author=cls.admin,
        )

    def test_anonymous_sees_only_published(self):
        response = self.client.get('/api/news/posts/')
        titles = [item['title'] for item in response.json()['results']]
        self.assertEqual(titles, ['Праздник'])

    def test_anonymous_cannot_comment(self):
        response = self.client.post(
            f'/api/news/posts/{self.published.pk}/comments/',
            {'text': 'Христос воскресе!'},
        )
        self.assertEqual(response.status_code, 401)

    def test_clean_comment_publishes(self):
        self.client.force_authenticate(self.reader)
        response = self.client.post(
            f'/api/news/posts/{self.published.pk}/comments/',
            {'text': 'Слава Богу!'},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['status'], 'published')

    def test_profanity_comment_blocks_and_hides_text(self):
        self.client.force_authenticate(self.reader)
        response = self.client.post(
            f'/api/news/posts/{self.published.pk}/comments/',
            {'text': 'Блядь, опять звонят в три ночи'},
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['status'], 'blocked')

        # Обычный читатель не видит blocked-комментарий в ветке.
        self.client.force_authenticate(User.objects.create_user(
            email='maria@church.ru', password='x', first_name='Мария',
        ))
        listing = self.client.get(f'/api/news/posts/{self.published.pk}/comments/')
        self.assertEqual(listing.json(), [])

    def test_moderation_flow(self):
        self.client.force_authenticate(self.reader)
        created = self.client.post(
            f'/api/news/posts/{self.published.pk}/comments/',
            {'text': 'Нахуй ваши колокола'},
        ).json()

        self.client.force_authenticate(self.admin)
        blocked = self.client.get('/api/news/comments/blocked/')
        self.assertEqual(len(blocked.json()), 1)
        self.assertIn('колокола', blocked.json()[0]['text'])

        published = self.client.post(f"/api/news/comments/{created['id']}/publish/")
        self.assertEqual(published.json()['status'], 'published')

        listing = self.client.get(f'/api/news/posts/{self.published.pk}/comments/')
        self.assertEqual(len(listing.json()), 1)

    def test_comments_disabled_on_post(self):
        post = NewsPost.objects.create(
            title='Без комментариев', is_published=True,
            allow_comments=False, author=self.admin,
        )
        self.client.force_authenticate(self.reader)
        response = self.client.post(
            f'/api/news/posts/{post.pk}/comments/', {'text': 'Мир вам'}
        )
        self.assertEqual(response.status_code, 403)

    def test_pinned_separate_from_feed(self):
        NewsPost.objects.create(
            title='Важное', is_published=True, is_pinned=True, author=self.admin,
        )
        pinned = self.client.get('/api/news/posts/pinned/').json()
        self.assertEqual([item['title'] for item in pinned['results']], ['Важное'])

        feed = self.client.get('/api/news/posts/?exclude_pinned=true').json()
        self.assertEqual([item['title'] for item in feed['results']], ['Праздник'])

    def test_regular_user_cannot_create_post(self):
        self.client.force_authenticate(self.reader)
        response = self.client.post('/api/news/posts/', {'title': 'От прихожан'})
        self.assertEqual(response.status_code, 403)

    def test_xss_sanitized_on_create(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            '/api/news/posts/',
            {
                'title': 'Чистая публикация',
                'body': '<p>ок</p><script>alert(1)</script>',
                'is_published': 'true',
            },
        )
        self.assertEqual(response.status_code, 201)
        post = NewsPost.objects.get(pk=response.json()['id'])
        self.assertNotIn('script', post.body)

    def test_post_without_cover_is_ready(self):
        """Новость без обложки не должна висеть в «обложка обрабатывается»."""
        self.client.force_authenticate(self.admin)
        response = self.client.post('/api/news/posts/', {'title': 'Без обложки'})
        self.assertEqual(response.status_code, 201)
        post = NewsPost.objects.get(pk=response.json()['id'])
        self.assertEqual(post.cover_status, NewsPost.CoverStatus.READY)

    def test_reply_to_foreign_post_rejected(self):
        other = NewsPost.objects.create(
            title='Другая', is_published=True, author=self.admin,
        )
        comment = NewsComment.objects.create(
            post=other, author=self.reader, text='Иногда',
        )
        self.client.force_authenticate(self.reader)
        response = self.client.post(
            f'/api/news/posts/{self.published.pk}/comments/',
            {'text': 'Ответ', 'parent': comment.pk},
        )
        self.assertEqual(response.status_code, 400)


class CoverProcessingTests(TestCase):
    """Celery-задача обработки обложки: WebP + центральный кроп 16:9."""

    # override_settings вычисляется при объявлении класса, поэтому
    # каталог создаётся на уровне модуля и чистится в tearDown.
    MEDIA_ROOT = tempfile.mkdtemp(prefix='news-test-')

    def tearDown(self):
        root = Path(self.MEDIA_ROOT)
        for child in root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    @override_settings(MEDIA_ROOT=MEDIA_ROOT)
    def test_cover_converted_to_webp_16x9(self):
        from PIL import Image

        buffer = BytesIO()
        Image.new('RGB', (1200, 800), (120, 90, 60)).save(
            buffer, format='JPEG', quality=95
        )

        post = NewsPost.objects.create(title='Обложка')
        post.cover_original.save('test.jpg', ContentFile(buffer.getvalue()), save=False)
        post.save()

        result = process_cover(post.pk)
        self.assertEqual(result['status'], 'ready')

        post.refresh_from_db()
        self.assertIsNotNone(post.cover)
        self.assertEqual(post.cover_status, NewsPost.CoverStatus.READY)
        self.assertAlmostEqual(
            post.cover_width / post.cover_height, 16 / 9, delta=0.01
        )

        with Image.open(post.cover.path) as cover:
            self.assertEqual(cover.format, 'WEBP')

        # Миниатюра для ленты и удалённый оригинал.
        self.assertIsNotNone(post.cover_thumb)
        self.assertFalse(bool(post.cover_original))


def _app_with_user(user):
    """Consumer без HTTP-слоя: подставляем готового пользователя в scope."""

    async def app(scope, receive, send):
        scope['user'] = user
        await AdminNotificationsConsumer.as_asgi()(scope, receive, send)

    return app


class AdminSocketTests(SimpleTestCase):
    """WebSocket-канал модерации: доступ только админам, события доходят."""

    async def test_admin_connects_and_receives_blocked_event(self):
        admin = SimpleNamespace(
            is_authenticated=True, is_admin=True, id=7, first_name='Андрей'
        )
        communicator = WebsocketCommunicator(
            _app_with_user(admin), '/ws/notifications/'
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        hello = await communicator.receive_json_from()
        self.assertEqual(hello['event'], 'connected')

        layer = get_channel_layer()
        await layer.group_send(
            ADMIN_GROUP,
            {
                'type': 'news.event',
                'event': 'comment.blocked',
                'payload': {'comment_id': 42, 'post_title': 'Праздник'},
            },
        )
        message = await communicator.receive_json_from()
        self.assertEqual(message['event'], 'comment.blocked')
        self.assertEqual(message['payload']['comment_id'], 42)

        await communicator.disconnect()

    async def test_regular_user_is_rejected(self):
        reader = SimpleNamespace(
            is_authenticated=True, is_admin=False, id=8, first_name='Пётр'
        )
        communicator = WebsocketCommunicator(
            _app_with_user(reader), '/ws/notifications/'
        )
        connected, code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4403)

    async def test_anonymous_is_rejected(self):
        anonymous = SimpleNamespace(is_authenticated=False, id=None)
        communicator = WebsocketCommunicator(
            _app_with_user(anonymous), '/ws/notifications/'
        )
        connected, code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4403)


class PublishEventTests(SimpleTestCase):
    """publish_admin_event не падает без подключённых клиентов."""

    def test_publish_without_connections(self):
        publish_admin_event('comment.blocked', {'comment_id': 1})


class JWTMiddlewareTests(TransactionTestCase):
    """Токен из query-параметра разворачивается в пользователя."""

    def test_valid_token_resolves_user(self):
        user = User.objects.create_user(
            email='admin@church.ru', password='x', first_name='Андрей',
            role=User.Role.ADMIN,
        )
        token = str(AccessToken.for_user(user))

        from asgiref.sync import async_to_sync

        resolved = async_to_sync(get_user)(token)
        self.assertEqual(resolved.pk, user.pk)

    def test_invalid_token_is_anonymous(self):
        from asgiref.sync import async_to_sync

        resolved = async_to_sync(get_user)('не-токен')
        self.assertFalse(resolved.is_authenticated)
