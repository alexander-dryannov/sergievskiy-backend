"""
Тесты раздела «Контакты».

Запуск с изолированными настройками (SQLite in-memory):
    DJANGO_SETTINGS_MODULE=config.settings_test uv run python manage.py test apps.contacts
"""

import json

from rest_framework.test import APITestCase

from apps.contacts.models import ContactEmail, ContactInfo, ContactPhone
from apps.core.models import User


class ContactInfoApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email='admin@church.ru', password='x', first_name='Андрей',
            role=User.Role.ADMIN,
        )
        cls.reader = User.objects.create_user(
            email='petr@church.ru', password='x', first_name='Пётр',
        )

    def test_anonymous_gets_empty_contacts(self):
        """GET без сохранённой записи отдаёт пустой ответ и не создаёт её."""
        response = self.client.get('/api/contacts/info/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['address'], '')
        self.assertEqual(data['phones'], [])
        self.assertEqual(data['emails'], [])
        self.assertEqual(ContactInfo.objects.count(), 0)

    def test_repeated_get_keeps_single_record(self):
        self.client.get('/api/contacts/info/')
        self.client.get('/api/contacts/info/')
        self.assertEqual(ContactInfo.objects.count(), 0)

    def test_regular_user_cannot_write(self):
        self.client.force_authenticate(self.reader)
        response = self.client.patch(
            '/api/contacts/info/', {'address': 'Москва'}
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_updates_contacts_with_lists(self):
        self.client.force_authenticate(self.admin)
        payload = {
            'address': 'Москва, ул. Сергия Радонежского, д. 1',
            'yandex_map_iframe': '<iframe src="https://yandex.ru/map-widget/"></iframe>',
            'phones': json.dumps([
                {'kind': 'Главный храм', 'number': '+7 (495) 123-45-67'},
                {'kind': 'Служба милосердия', 'number': '+7 (495) 765-43-21'},
            ]),
            'emails': json.dumps([
                {'kind': 'Канцелярия', 'email': 'office@church.ru'},
            ]),
        }
        response = self.client.patch('/api/contacts/info/', payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['address'], payload['address'])
        self.assertEqual(len(data['phones']), 2)
        self.assertEqual(data['phones'][0]['kind'], 'Главный храм')
        self.assertEqual(data['emails'][0]['email'], 'office@church.ru')

        self.assertEqual(ContactPhone.objects.count(), 2)
        self.assertEqual(ContactEmail.objects.count(), 1)
        self.assertEqual(ContactInfo.objects.count(), 1)

    def test_empty_numbers_and_emails_are_skipped(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch('/api/contacts/info/', {
            'address': 'Москва',
            'phones': json.dumps([{'kind': 'Пусто', 'number': '  '}]),
            'emails': json.dumps([{'kind': 'Пусто', 'email': ''}]),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['phones'], [])
        self.assertEqual(response.json()['emails'], [])

    def test_patch_without_lists_keeps_them(self):
        self.client.force_authenticate(self.admin)
        self.client.patch('/api/contacts/info/', {
            'address': 'Москва',
            'phones': json.dumps([{'kind': 'Храм', 'number': '123'}]),
            'emails': json.dumps([{'kind': 'Канцелярия', 'email': 'a@b.ru'}]),
        })
        response = self.client.patch(
            '/api/contacts/info/', {'address': 'Новый адрес'}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['address'], 'Новый адрес')
        self.assertEqual(len(data['phones']), 1)
        self.assertEqual(len(data['emails']), 1)

    def test_address_is_required(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch('/api/contacts/info/', {'address': '  '})
        self.assertEqual(response.status_code, 400)
        self.assertIn('address', response.json())

    def test_osm_requires_coordinates(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch('/api/contacts/info/', {
            'address': 'Москва',
            'map_provider': 'osm',
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn('map_lat', response.json())

    def test_osm_with_coordinates_saved(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch('/api/contacts/info/', {
            'address': 'Москва',
            'map_provider': 'osm',
            'map_lat': '55.755826',
            'map_lng': '37.617300',
            'map_zoom': 15,
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['map_provider'], 'osm')
        self.assertEqual(float(data['map_lat']), 55.755826)
        self.assertEqual(float(data['map_lng']), 37.617300)
        self.assertEqual(data['map_zoom'], 15)

    def test_yandex_provider_needs_no_coordinates(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch('/api/contacts/info/', {
            'address': 'Москва',
            'map_provider': 'yandex',
            'yandex_map_iframe': '<iframe src="https://yandex.ru/map-widget/"></iframe>',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['map_provider'], 'yandex')
