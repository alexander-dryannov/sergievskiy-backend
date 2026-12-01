import json

from django.conf import settings
from django.http import QueryDict
from rest_framework import serializers

from apps.clergy.models import (
    AwardEntry,
    ClergyMember,
    EducationEntry,
    MemberRole,
)
from apps.gallery.storage import storage_url


class EducationEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = EducationEntry
        fields = ['year', 'institution', 'specialty']


class AwardEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = AwardEntry
        fields = ['year', 'title']


class ClergyMemberSerializer(serializers.ModelSerializer):
    """
    Полный профиль священнослужителя.

    Список духовенства и детальная панель получают один и тот же payload,
    поэтому переключение между карточками происходит мгновенно, без
    дополнительных запросов.
    """

    full_name = serializers.CharField(read_only=True)
    surname_name = serializers.CharField(read_only=True)
    full_address = serializers.CharField(read_only=True)
    photo_url = serializers.SerializerMethodField()
    photo_avatar_url = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    secular_education = serializers.SerializerMethodField()
    spiritual_education = serializers.SerializerMethodField()
    awards = serializers.SerializerMethodField()
    deacon_ordination = serializers.SerializerMethodField()
    priest_ordination = serializers.SerializerMethodField()
    personal = serializers.SerializerMethodField()

    class Meta:
        model = ClergyMember
        fields = [
            'id',
            'rank',
            'last_name',
            'first_name',
            'patronymic',
            'position',
            'full_name',
            'surname_name',
            'photo_url',
            'photo_avatar_url',
            'roles',
            'deanery',
            'current_position',
            # Отдельные части адреса нужны форме правки; в публичном
            # ответе они не лишние — full_address собирается из них.
            'temple',
            'city',
            'street',
            'house_number',
            'full_address',
            'biography',
            'secular_education_level',
            'secular_education',
            'spiritual_education',
            'deacon_ordination',
            'priest_ordination',
            'personal',
            'awards',
            # Флаги нужны админ-ленте; для публики безвредны.
            'is_published',
            'sort_order',
            'photo_status',
            'photo_shape',
        ]

    def get_photo_url(self, obj: ClergyMember) -> str:
        if obj.photo:
            return storage_url(obj.photo.name)
        return ''

    def get_photo_avatar_url(self, obj: ClergyMember) -> str:
        # Для списка хватит аватара: тот же кроп 1:1, но заметно легче вес.
        if obj.photo_avatar:
            return storage_url(obj.photo_avatar.name)
        if obj.photo:
            return storage_url(obj.photo.name)
        return ''

    def get_roles(self, obj: ClergyMember) -> list[str]:
        return [role.title for role in obj.member_roles.all()]

    def get_secular_education(self, obj: ClergyMember) -> list[dict]:
        entries = obj.education_entries.filter(kind=EducationEntry.Kind.SECULAR)
        return EducationEntrySerializer(entries, many=True).data

    def get_spiritual_education(self, obj: ClergyMember) -> list[dict]:
        entries = obj.education_entries.filter(kind=EducationEntry.Kind.SPIRITUAL)
        return EducationEntrySerializer(entries, many=True).data

    def get_awards(self, obj: ClergyMember) -> list[dict]:
        return AwardEntrySerializer(obj.award_entries.all(), many=True).data

    def _ordination(self, date, bishop: str, temple: str) -> dict | None:
        if not (date or bishop or temple):
            return None
        return {
            'date': date.isoformat() if date else '',
            'bishop': bishop,
            'temple': temple,
        }

    def get_deacon_ordination(self, obj: ClergyMember) -> dict | None:
        return self._ordination(
            obj.deacon_ordination_date,
            obj.deacon_ordination_bishop,
            obj.deacon_ordination_temple,
        )

    def get_priest_ordination(self, obj: ClergyMember) -> dict | None:
        return self._ordination(
            obj.priest_ordination_date,
            obj.priest_ordination_bishop,
            obj.priest_ordination_temple,
        )

    def get_personal(self, obj: ClergyMember) -> dict:
        return {
            'name_day': obj.name_day.isoformat() if obj.name_day else '',
            'birth_date': obj.birth_date.isoformat() if obj.birth_date else '',
        }


class ClergyMemberWriteSerializer(serializers.ModelSerializer):
    """
    Создание/правка священнослужителя администратором.

    Списки (roles, education, awards) приходят JSON-строками: форма
    multipart с файлом фото не умеет вложенный JSON в теле запроса.
    """

    photo = serializers.FileField(write_only=True, required=False, allow_null=True)
    remove_photo = serializers.BooleanField(
        write_only=True, required=False, default=False
    )
    roles = serializers.CharField(write_only=True, required=False, allow_blank=True)
    secular_education = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    spiritual_education = serializers.CharField(
        write_only=True, required=False, allow_blank=True
    )
    awards = serializers.CharField(write_only=True, required=False, allow_blank=True)

    LIST_FIELDS = ('roles', 'secular_education', 'spiritual_education', 'awards')
    DATE_FIELDS = (
        'deacon_ordination_date', 'priest_ordination_date',
        'name_day', 'birth_date',
    )

    class Meta:
        model = ClergyMember
        fields = [
            'id', 'rank', 'last_name', 'first_name', 'patronymic', 'position',
            'photo', 'remove_photo', 'photo_shape',
            'roles', 'deanery', 'current_position',
            'temple', 'city', 'street', 'house_number', 'biography',
            'secular_education_level',
            'secular_education', 'spiritual_education',
            'deacon_ordination_date', 'deacon_ordination_bishop',
            'deacon_ordination_temple',
            'priest_ordination_date', 'priest_ordination_bishop',
            'priest_ordination_temple',
            'name_day', 'birth_date', 'awards',
            'is_published', 'sort_order',
        ]
        read_only_fields = ['id']

    def to_internal_value(self, data):
        # Multipart присылает всё строками: пустые даты ломают DateField,
        # а JSON-списки распакуем в create/update вручную.
        # QueryDict — подкласс dict, поэтому проверяем его отдельно:
        # dict(QueryDict) развернул бы значения в списки.
        if isinstance(data, QueryDict):
            data = data.dict()
        else:
            data = dict(data)
        for field in self.DATE_FIELDS:
            if data.get(field) == '':
                data[field] = None
        return super().to_internal_value(data)

    def _parse_list(self, raw, name: str) -> list:
        if raw in (None, ''):
            return []
        try:
            value = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            raise serializers.ValidationError(
                {name: ['Ожидается корректный JSON-список.']})
        if not isinstance(value, list):
            raise serializers.ValidationError({name: ['Ожидается список.']})
        return value

    def _clean(self, validated_data):
        """Достаёт и нормализует вложенные списки из validated_data."""
        roles = [
            str(item).strip()
            for item in self._parse_list(validated_data.pop('roles', None), 'roles')
            if str(item).strip()
        ]
        education = {}
        for field, kind in (
            ('secular_education', EducationEntry.Kind.SECULAR),
            ('spiritual_education', EducationEntry.Kind.SPIRITUAL),
        ):
            entries = []
            for item in self._parse_list(validated_data.pop(field, None), field):
                if not isinstance(item, dict) or not str(
                    item.get('institution', '')
                ).strip():
                    continue
                entries.append({
                    'kind': kind,
                    'year': str(item.get('year', '')).strip(),
                    'institution': str(item.get('institution', '')).strip(),
                    'specialty': str(item.get('specialty', '')).strip(),
                })
            education[kind] = entries
        awards = []
        for item in self._parse_list(validated_data.pop('awards', None), 'awards'):
            if not isinstance(item, dict) or not str(item.get('title', '')).strip():
                continue
            awards.append({
                'year': str(item.get('year', '')).strip(),
                'title': str(item.get('title', '')).strip(),
            })
        return roles, education, awards

    def _sync_lists(self, member: ClergyMember, roles, education, awards) -> None:
        member.member_roles.all().delete()
        MemberRole.objects.bulk_create(
            MemberRole(member=member, title=title, sort_order=index)
            for index, title in enumerate(roles)
        )
        member.education_entries.all().delete()
        EducationEntry.objects.bulk_create(
            EducationEntry(member=member, sort_order=index, **entry)
            for kind_entries in education.values()
            for index, entry in enumerate(kind_entries)
        )
        member.award_entries.all().delete()
        AwardEntry.objects.bulk_create(
            AwardEntry(member=member, sort_order=index, **award)
            for index, award in enumerate(awards)
        )

    def validate_rank(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите сан.')
        return value

    def validate_last_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите фамилию.')
        return value

    def validate_first_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите имя.')
        return value

    def validate_position(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите должность.')
        return value

    def validate_photo(self, value):
        if value is None:
            return None
        allowed = ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'avif')
        extension = (
            value.name.rsplit('.', 1)[-1].lower() if '.' in value.name else ''
        )
        if extension not in allowed:
            raise serializers.ValidationError(
                'Фото может быть изображением (JPG, PNG, WebP и т.п.).'
            )
        limit_mb = getattr(settings, 'CLERGY_MAX_UPLOAD_MB', 10)
        if value.size > limit_mb * 1024 * 1024:
            raise serializers.ValidationError(
                f'Файл фото больше {limit_mb} МБ.'
            )
        return value

    def _queue_processing(self, member: ClergyMember) -> None:
        from django.db import transaction

        from apps.clergy.tasks import process_photo

        transaction.on_commit(lambda: process_photo.delay(member.pk))

    def create(self, validated_data) -> ClergyMember:
        photo = validated_data.pop('photo', None)
        validated_data.pop('remove_photo', None)
        roles, education, awards = self._clean(validated_data)
        member = ClergyMember.objects.create(**validated_data)
        self._sync_lists(member, roles, education, awards)
        if photo:
            member.photo_original = photo
            member.photo_status = ClergyMember.PhotoStatus.PENDING
            member.save(update_fields=['photo_original', 'photo_status'])
            self._queue_processing(member)
        return member

    def update(self, instance: ClergyMember, validated_data) -> ClergyMember:
        photo = validated_data.pop('photo', None)
        remove_photo = validated_data.pop('remove_photo', False)

        # Списки синхронизируем только если поле реально приходило:
        # PATCH с одним флагом публикации не должен стирать награды.
        lists = None
        if any(field in self.initial_data for field in self.LIST_FIELDS):
            lists = self._clean(validated_data)
        else:
            for field in self.LIST_FIELDS:
                validated_data.pop(field, None)

        for field, value in validated_data.items():
            setattr(instance, field, value)

        if photo:
            for file in (
                instance.photo,
                instance.photo_avatar,
                instance.photo_original,
            ):
                if file:
                    file.delete(save=False)
            instance.photo_original = photo
            instance.photo_status = ClergyMember.PhotoStatus.PENDING
        elif remove_photo:
            for file in (
                instance.photo,
                instance.photo_avatar,
                instance.photo_original,
            ):
                if file:
                    file.delete(save=False)
            instance.photo = None
            instance.photo_avatar = None
            instance.photo_original = None
            instance.photo_status = ClergyMember.PhotoStatus.READY
        instance.save()

        if lists is not None:
            self._sync_lists(instance, *lists)
        if photo:
            self._queue_processing(instance)
        return instance