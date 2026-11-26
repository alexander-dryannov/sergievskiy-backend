import json

from django.http import QueryDict
from rest_framework import serializers

from apps.contacts.models import ContactEmail, ContactInfo, ContactPhone


class ContactPhoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactPhone
        fields = ['kind', 'number']


class ContactEmailSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactEmail
        fields = ['kind', 'email']


class ContactInfoSerializer(serializers.ModelSerializer):
    """Публичное представление контактов: телефоны и email — списками."""

    phones = serializers.SerializerMethodField()
    emails = serializers.SerializerMethodField()

    class Meta:
        model = ContactInfo
        fields = [
            'address',
            'map_provider',
            'yandex_map_iframe',
            'map_lat',
            'map_lng',
            'map_zoom',
            'phones',
            'emails',
        ]

    def get_phones(self, obj: ContactInfo) -> list[dict]:
        return ContactPhoneSerializer(obj.phones.all(), many=True).data

    def get_emails(self, obj: ContactInfo) -> list[dict]:
        return ContactEmailSerializer(obj.emails.all(), many=True).data


class ContactInfoWriteSerializer(serializers.ModelSerializer):
    """
    Правка контактов администратором.

    Списки телефонов и email приходят JSON-строками (как в разделе
    «Духовенство»): так их принимает и multipart, и обычный JSON.
    """

    phones = serializers.CharField(write_only=True, required=False, allow_blank=True)
    emails = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = ContactInfo
        fields = [
            'address',
            'map_provider',
            'yandex_map_iframe',
            'map_lat',
            'map_lng',
            'map_zoom',
            'phones',
            'emails',
        ]

    def to_internal_value(self, data):
        if isinstance(data, QueryDict):
            data = data.dict()
        else:
            data = dict(data)
        # Пустые строки из формы ломают DecimalField — трактуем как «не задано».
        for field in ('map_lat', 'map_lng'):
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
        phones = []
        for item in self._parse_list(validated_data.pop('phones', None), 'phones'):
            if not isinstance(item, dict):
                continue
            number = str(item.get('number', '')).strip()
            if number:
                phones.append({
                    'kind': str(item.get('kind', '')).strip(),
                    'number': number,
                })

        emails = []
        for item in self._parse_list(validated_data.pop('emails', None), 'emails'):
            if not isinstance(item, dict):
                continue
            email = str(item.get('email', '')).strip()
            if email:
                emails.append({
                    'kind': str(item.get('kind', '')).strip(),
                    'email': email,
                })
        return phones, emails

    def _sync_lists(self, instance: ContactInfo, phones, emails) -> None:
        instance.phones.all().delete()
        ContactPhone.objects.bulk_create(
            ContactPhone(contact=instance, sort_order=index, **phone)
            for index, phone in enumerate(phones)
        )
        instance.emails.all().delete()
        ContactEmail.objects.bulk_create(
            ContactEmail(contact=instance, sort_order=index, **email)
            for index, email in enumerate(emails)
        )

    def validate_address(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Укажите адрес храма.')
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        # Координаты проверяем только когда способ карты явно выбран в запросе:
        # PATCH одного адреса не должен требовать координат.
        if attrs.get('map_provider') == 'osm':
            if attrs.get('map_lat') is None or attrs.get('map_lng') is None:
                raise serializers.ValidationError({
                    'map_lat': 'Укажите координаты для OpenStreetMap.',
                    'map_lng': 'Укажите координаты для OpenStreetMap.',
                })
        return attrs

    def create(self, validated_data) -> ContactInfo:
        phones, emails = self._clean(validated_data)
        instance = ContactInfo.objects.create(**validated_data)
        self._sync_lists(instance, phones, emails)
        return instance

    def update(self, instance: ContactInfo, validated_data) -> ContactInfo:
        lists = None
        if any(field in self.initial_data for field in ('phones', 'emails')):
            lists = self._clean(validated_data)
        else:
            for field in ('phones', 'emails'):
                validated_data.pop(field, None)

        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()

        if lists is not None:
            self._sync_lists(instance, *lists)
        return instance
