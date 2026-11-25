"""
Тесты раздела «Духовенство».

Запуск с изолированными настройками (SQLite in-memory):
    DJANGO_SETTINGS_MODULE=config.settings_test uv run python manage.py test apps.clergy
"""

import json

from django.test import TestCase
from rest_framework.test import APITestCase

from apps.clergy.models import AwardEntry, ClergyMember, EducationEntry, MemberRole
from apps.core.models import User


class ClergyApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email='admin@church.ru', password='x', first_name='Андрей',
            role=User.Role.ADMIN,
        )
        cls.reader = User.objects.create_user(
            email='petr@church.ru', password='x', first_name='Пётр',
        )
        cls.rector = ClergyMember.objects.create(
            rank='Протоиерей', last_name='Иванов', first_name='Сергий',
            position='Настоятель', is_published=True,
        )
        MemberRole.objects.create(member=cls.rector, title='Настоятель храма')
        MemberRole.objects.create(member=cls.rector, title='Духовник', sort_order=1)
        EducationEntry.objects.create(
            member=cls.rector, kind=EducationEntry.Kind.SECULAR,
            year='1990', institution='МГУ', specialty='Историк',
        )
        EducationEntry.objects.create(
            member=cls.rector, kind=EducationEntry.Kind.SPIRITUAL,
            year='2000', institution='МДА',
        )
        AwardEntry.objects.create(
            member=cls.rector, year='2020', title='Наперсный крест',
        )
        cls.hidden = ClergyMember.objects.create(
            rank='Иерей', last_name='Петров', first_name='Николай',
            position='Клирик', is_published=False,
        )

    def test_anonymous_sees_only_published(self):
        response = self.client.get('/api/clergy/members/')
        self.assertEqual(response.status_code, 200)
        names = [item['full_name'] for item in response.json()]
        self.assertEqual(names, ['Сергий Иванов'])

    def test_list_carries_full_profile_for_instant_switch(self):
        """Переключение карточек не требует второго запроса: детали уже в списке."""
        item = self.client.get('/api/clergy/members/').json()[0]
        self.assertEqual(item['roles'], ['Настоятель храма', 'Духовник'])
        self.assertEqual(item['secular_education'][0]['institution'], 'МГУ')
        self.assertEqual(item['spiritual_education'][0]['institution'], 'МДА')
        self.assertEqual(item['awards'][0]['title'], 'Наперсный крест')

    def test_empty_blocks_serialized_as_empty(self):
        """Пустые поля не должны появляться как «null» с заголовком на фронте."""
        item = self.client.get('/api/clergy/members/').json()[0]
        self.assertEqual(item['deanery'], '')
        self.assertIsNone(item['deacon_ordination'])
        self.assertIsNone(item['priest_ordination'])

    def test_ordination_serialized_when_filled(self):
        self.rector.deacon_ordination_date = '2001-05-12'
        self.rector.deacon_ordination_bishop = 'Епископ Марк'
        self.rector.deacon_ordination_temple = 'Успенский собор'
        self.rector.save()
        item = self.client.get('/api/clergy/members/').json()[0]
        self.assertEqual(
            item['deacon_ordination'],
            {'date': '2001-05-12', 'bishop': 'Епископ Марк',
             'temple': 'Успенский собор'},
        )

    def test_full_address_joins_parts(self):
        self.rector.temple = 'Храм свт. Николая'
        self.rector.city = 'Москва'
        self.rector.street = 'Малая Лубянка'
        self.rector.house_number = '12'
        self.rector.save()
        item = self.client.get('/api/clergy/members/').json()[0]
        self.assertEqual(
            item['full_address'], 'Храм свт. Николая, Москва, Малая Лубянка, д. 12'
        )

    def test_regular_user_cannot_write(self):
        self.client.force_authenticate(self.reader)
        response = self.client.post(
            '/api/clergy/members/',
            {'rank': 'Иерей', 'last_name': 'Сидоров', 'first_name': 'Павел',
             'position': 'Клирик'},
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_creates_member(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            '/api/clergy/members/',
            {'rank': 'Диакон', 'last_name': 'Смирнов', 'first_name': 'Иоанн',
             'position': 'Псаломщик'},
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            ClergyMember.objects.filter(last_name='Смирнов').exists()
        )

    def test_photo_without_upload_is_ready(self):
        """Запись без фото не должна висеть в статусе обработки."""
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            '/api/clergy/members/',
            {'rank': 'Иерей', 'last_name': 'Алексеев', 'first_name': 'Димитрий',
             'position': 'Клирик'},
        )
        member = ClergyMember.objects.get(pk=response.json()['id'])
        self.assertEqual(member.photo_status, ClergyMember.PhotoStatus.READY)

    def test_admin_creates_member_with_lists(self):
        """Списки приходят JSON-строками в multipart — форма с фото."""
        self.client.force_authenticate(self.admin)
        payload = {
            'rank': 'Иерей',
            'last_name': 'Сидоров',
            'first_name': 'Павел',
            'position': 'Клирик',
            'roles': json.dumps(['Клирик', 'Учитель воскресной школы']),
            'secular_education': json.dumps([
                {'year': '2010', 'institution': 'МГУ', 'specialty': 'Филолог'},
            ]),
            'spiritual_education': json.dumps([
                {'year': '2015', 'institution': 'МДА', 'specialty': ''},
            ]),
            'awards': json.dumps([{'year': '2022', 'title': 'Камилавка'}]),
        }
        response = self.client.post(
            '/api/clergy/members/', payload, format='multipart'
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['roles'], ['Клирик', 'Учитель воскресной школы'])
        self.assertEqual(data['secular_education'][0]['institution'], 'МГУ')
        self.assertEqual(data['spiritual_education'][0]['institution'], 'МДА')
        self.assertEqual(data['awards'][0]['title'], 'Камилавка')

        member = ClergyMember.objects.get(pk=data['id'])
        self.assertEqual(member.member_roles.count(), 2)
        self.assertEqual(member.education_entries.count(), 2)
        self.assertEqual(member.award_entries.count(), 1)

    def test_patch_without_lists_keeps_them(self):
        """PATCH одного флага не должен стирать образование и награды."""
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            f'/api/clergy/members/{self.rector.pk}/',
            {'is_published': False},
            format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        self.rector.refresh_from_db()
        self.assertFalse(self.rector.is_published)
        self.assertEqual(self.rector.member_roles.count(), 2)
        self.assertEqual(self.rector.award_entries.count(), 1)
        self.assertEqual(self.rector.education_entries.count(), 2)

    def test_patch_with_empty_list_clears_it(self):
        self.client.force_authenticate(self.admin)
        self.client.patch(
            f'/api/clergy/members/{self.rector.pk}/',
            {'awards': '[]'},
            format='multipart',
        )
        self.assertEqual(self.rector.award_entries.count(), 0)

    def test_empty_date_clears_field(self):
        """Пустая строка из input type=date не должна ломать DateField."""
        self.rector.deacon_ordination_date = '2001-05-12'
        self.rector.save()
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            f'/api/clergy/members/{self.rector.pk}/',
            {'deacon_ordination_date': ''},
            format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        self.rector.refresh_from_db()
        self.assertIsNone(self.rector.deacon_ordination_date)

    def test_required_fields_validated(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            '/api/clergy/members/',
            {'rank': '  ', 'last_name': 'Иванов', 'first_name': 'Пётр',
             'position': 'Клирик'},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('rank', response.json())


class ClergyModelTests(TestCase):
    def test_member_str_and_names(self):
        member = ClergyMember.objects.create(
            rank='Протоиерей', last_name='Иванов', first_name='Сергий',
            patronymic='Петрович', position='Настоятель',
        )
        self.assertEqual(member.full_name, 'Сергий Петрович Иванов')
        self.assertEqual(member.surname_name, 'Иванов Сергий')
        self.assertEqual(str(member), 'Протоиерей Иванов Сергий')

    def test_full_address_partial_fields(self):
        member = ClergyMember.objects.create(
            rank='Иерей', last_name='П.', first_name='Н.', position='Клирик',
            city='Москва',
        )
        self.assertEqual(member.full_address, 'Москва')
