"""
Тесты аутентификации: вход и обновление токенов с учётом режима
«ведутся работы» и разлогина сохранением настроек сайта.

Запуск с изолированными настройками (SQLite in-memory, in-memory канал-слой):
    uv run python manage.py test apps.users --settings=config.settings_test
"""

from rest_framework.test import APITestCase

from apps.core.models import SiteSettings, User


class TokenFlowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email='admin@church.ru', password='x', first_name='Андрей',
            role=User.Role.ADMIN,
        )
        cls.reader = User.objects.create_user(
            email='petr@church.ru', password='x', first_name='Пётр',
        )

    # --- Помощники ---

    def _login(self, user) -> dict:
        response = self.client.post(
            '/api/auth/login/', {'email': user.email, 'password': 'x'}
        )
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def _refresh(self, refresh: str):
        return self.client.post('/api/auth/refresh/', {'refresh': refresh})

    def _get_profile(self, access: str):
        return self.client.get(
            '/api/auth/profile/', HTTP_AUTHORIZATION=f'Bearer {access}'
        )

    def _maintenance_on(self) -> None:
        """
        Режим работ без инвалидации токенов.

        queryset.update() минует save(), поэтому auth_invalid_before не
        двигается: отказ обязан прийти именно по признаку maintenance_mode.
        """
        settings_obj = SiteSettings.objects.create()
        SiteSettings.objects.filter(pk=settings_obj.pk).update(
            maintenance_mode=True
        )

    def _invalidate_tokens(self) -> None:
        """Второе сохранение существующей записи аннулирует выданные токены."""
        SiteSettings.objects.create()
        SiteSettings.objects.first().save()

    # --- Вход ---

    def test_parishioner_cannot_login_during_maintenance(self):
        self._maintenance_on()
        response = self.client.post(
            '/api/auth/login/', {'email': self.reader.email, 'password': 'x'}
        )
        self.assertEqual(response.status_code, 401)

    def test_admin_can_login_during_maintenance(self):
        self._maintenance_on()
        response = self.client.post(
            '/api/auth/login/', {'email': self.admin.email, 'password': 'x'}
        )
        self.assertEqual(response.status_code, 200)

    # --- Refresh ---

    def test_refresh_returns_new_pair(self):
        tokens = self._login(self.reader)
        response = self._refresh(tokens['refresh'])
        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)

    def test_refresh_closed_for_parishioner_during_maintenance(self):
        """Refresh не должен обходить режим работ: он закрыт наравне со входом."""
        tokens = self._login(self.reader)
        self._maintenance_on()
        self.assertEqual(self._refresh(tokens['refresh']).status_code, 401)

    def test_refresh_open_for_admin_during_maintenance(self):
        tokens = self._login(self.admin)
        self._maintenance_on()
        self.assertEqual(self._refresh(tokens['refresh']).status_code, 200)

    def test_refresh_closed_after_settings_saved(self):
        """Разлогин настройками распространяется и на refresh-токен."""
        tokens = self._login(self.reader)
        self._invalidate_tokens()
        self.assertEqual(self._refresh(tokens['refresh']).status_code, 401)

    def test_refresh_open_for_admin_after_settings_saved(self):
        tokens = self._login(self.admin)
        self._invalidate_tokens()
        self.assertEqual(self._refresh(tokens['refresh']).status_code, 200)

    # --- Access-токен ---

    def test_parishioner_access_token_closed_during_maintenance(self):
        tokens = self._login(self.reader)
        self._maintenance_on()
        self.assertEqual(self._get_profile(tokens['access']).status_code, 401)

    def test_admin_access_token_survives_settings_saved(self):
        tokens = self._login(self.admin)
        self._invalidate_tokens()
        self.assertEqual(self._get_profile(tokens['access']).status_code, 200)

    def test_anonymous_public_read_untouched_by_maintenance(self):
        """Публичный контент остаётся доступным: режим работ — про пользователей."""
        self._maintenance_on()
        response = self.client.get('/api/news/posts/')
        self.assertEqual(response.status_code, 200)
