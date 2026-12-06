from datetime import timedelta

from rest_framework import serializers

from apps.schedule.models import (
    Day,
    Service,
    Week,
    WEEK_LENGTH,
    WEEK_START_WEEKDAY,
)


class ServiceSerializer(serializers.ModelSerializer):
    time = serializers.TimeField(format='%H:%M')
    kind_display = serializers.CharField(source='get_kind_display', read_only=True)

    class Meta:
        model = Service
        fields = ['id', 'day', 'time', 'kind', 'kind_display', 'title', 'note', 'is_feast']
        read_only_fields = ['id', 'day']


class DaySerializer(serializers.ModelSerializer):
    weekday = serializers.IntegerField(read_only=True)
    weekday_display = serializers.CharField(read_only=True)
    is_sunday = serializers.BooleanField(read_only=True)
    is_highlighted = serializers.BooleanField(read_only=True)
    services = ServiceSerializer(many=True, read_only=True)

    class Meta:
        model = Day
        fields = [
            'id', 'date', 'weekday', 'weekday_display',
            'dedication', 'is_feast', 'is_sunday', 'is_highlighted',
            'note', 'services',
        ]


class WeekListSerializer(serializers.ModelSerializer):
    end_date = serializers.DateField(read_only=True)
    date_range_display = serializers.CharField(read_only=True)
    days_count = serializers.SerializerMethodField()

    class Meta:
        model = Week
        fields = [
            'id', 'start_date', 'end_date', 'title',
            'date_range_display', 'days_count', 'is_published',
        ]

    def get_days_count(self, obj: Week) -> int:
        return obj.days.count()


class WeekDetailSerializer(serializers.ModelSerializer):
    end_date = serializers.DateField(read_only=True)
    date_range_display = serializers.CharField(read_only=True)
    days = DaySerializer(many=True, read_only=True)
    missing_dates = serializers.SerializerMethodField()

    class Meta:
        model = Week
        fields = [
            'id', 'start_date', 'end_date', 'title', 'note',
            'date_range_display', 'is_published', 'days', 'missing_dates',
            'created_at', 'updated_at',
        ]

    def get_missing_dates(self, obj: Week) -> list[str]:
        """Даты седмицы, для которых день удалён — фронт предложит вернуть."""
        existing = {day.date for day in obj.days.all()}
        return [
            (obj.start_date + timedelta(days=offset)).isoformat()
            for offset in range(WEEK_LENGTH)
            if (obj.start_date + timedelta(days=offset)) not in existing
        ]


class WeekWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Week
        fields = ['id', 'start_date', 'title', 'note', 'is_published']
        # Сообщение о дубликате иначе генерируется из verbose_name и читается
        # как «седмица с таким начало седмицы уже существует».
        extra_kwargs = {
            'start_date': {
                'error_messages': {
                    'unique': 'Седмица на эту неделю уже создана.',
                }
            }
        }

    def validate_start_date(self, value):
        if value.weekday() != WEEK_START_WEEKDAY:
            raise serializers.ValidationError(
                'Седмица должна начинаться с понедельника.'
            )

        # Даты уникальны глобально, поэтому новая седмица не должна
        # перекрывать уже существующую.
        week_end = value + timedelta(days=WEEK_LENGTH - 1)
        clash = Day.objects.filter(
            date__gte=value,
            date__lte=week_end,
        ).exclude(week=self.instance)
        if clash.exists():
            raise serializers.ValidationError(
                'На эти даты уже есть другая седмица — выберите другую неделю.'
            )
        return value

    def update(self, instance: Week, validated_data) -> Week:
        """
        При переносе седмицы сдвигаем её дни, чтобы даты не разъехались
        с самой седмицей.
        """
        new_start = validated_data.pop('start_date', None)

        if new_start and new_start != instance.start_date:
            shift = timedelta(days=(new_start - instance.start_date).days)
            instance.start_date = new_start
            instance.save(update_fields=['start_date'])

            for day in instance.days.all():
                day.date = day.date + shift
                day.save(update_fields=['date'])

        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()

        # Дни намеренно не пересоздаём: удалённый день должен остаться
        # удалённым. Восстановление — явные действия restore-day/restore-days.
        return instance


class DayWriteSerializer(serializers.ModelSerializer):
    """Правка дня: дата и седмица неизменны, меняется только содержание."""

    class Meta:
        model = Day
        fields = ['id', 'date', 'dedication', 'is_feast', 'note']
        read_only_fields = ['id', 'date']


class ServiceWriteSerializer(serializers.ModelSerializer):
    time = serializers.TimeField(format='%H:%M')

    class Meta:
        model = Service
        fields = ['id', 'day', 'time', 'kind', 'title', 'note', 'is_feast']

    def validate_day(self, day: Day):
        # В неопубликованную седмицу писать может только администратор —
        # это уже обеспечено правами, здесь проверяем лишь существование дня.
        if day.week_id is None:
            raise serializers.ValidationError('У дня нет седмицы.')
        return day
