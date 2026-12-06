from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import models

# Седмица начинается с понедельника и завершается воскресеньем.
WEEK_START_WEEKDAY = 0  # 0 = понедельник (date.weekday())
WEEK_LENGTH = 7

WEEKDAY_NAMES = (
    'Понедельник',
    'Вторник',
    'Среда',
    'Четверг',
    'Пятница',
    'Суббота',
    'Воскресенье',
)

MONTHS_GENITIVE = (
    'января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
    'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря',
)


class Week(models.Model):
    """Седмица — церковная неделя с понедельника по воскресенье."""

    start_date = models.DateField(
        'начало седмицы',
        unique=True,
        help_text='Дата понедельника. Седмица занимает 7 дней.',
    )
    title = models.CharField(
        'название',
        max_length=200,
        blank=True,
        help_text='Например: «Седмица 25-я по Пятидесятнице».',
    )
    note = models.TextField('примечание', blank=True)

    is_published = models.BooleanField(
        'опубликована',
        default=True,
        help_text='Неопубликованные седмицы видны только администраторам.',
    )

    created_at = models.DateTimeField('создана', auto_now_add=True)
    updated_at = models.DateTimeField('обновлена', auto_now=True)

    class Meta:
        verbose_name = 'седмица'
        verbose_name_plural = 'седмицы'
        ordering = ['-start_date']

    def __str__(self) -> str:
        label = self.title or f'Седмица с {self.start_date:%d.%m.%Y}'
        return label

    @property
    def end_date(self) -> date:
        return self.start_date + timedelta(days=WEEK_LENGTH - 1)

    @property
    def date_range_display(self) -> str:
        end = self.end_date
        start_month = MONTHS_GENITIVE[self.start_date.month - 1]
        end_month = MONTHS_GENITIVE[end.month - 1]
        if self.start_date.month == end.month:
            return f'{self.start_date.day}–{end.day} {end_month} {end.year}'
        return (
            f'{self.start_date.day} {start_month} – '
            f'{end.day} {end_month} {end.year}'
        )

    def clean(self) -> None:
        super().clean()
        if self.start_date and self.start_date.weekday() != WEEK_START_WEEKDAY:
            raise ValidationError({
                'start_date': 'Седмица должна начинаться с понедельника.',
            })

    def sync_days(self) -> None:
        """Создаёт недостающие дни седмицы (по одному на каждую дату)."""
        existing = set(self.days.values_list('date', flat=True))
        to_create = [
            Day(week=self, date=self.start_date + timedelta(days=offset))
            for offset in range(WEEK_LENGTH)
            if self.start_date + timedelta(days=offset) not in existing
        ]
        if to_create:
            Day.objects.bulk_create(to_create)


class Day(models.Model):
    """День седмицы: дата, кому посвящена служба, признак праздника."""

    week = models.ForeignKey(
        Week,
        verbose_name='седмица',
        related_name='days',
        on_delete=models.CASCADE,
    )
    date = models.DateField('дата', unique=True)

    dedication = models.CharField(
        'кому служба',
        max_length=250,
        blank=True,
        help_text='Например: «Неделя 25-я по Пятидесятнице» или имя святого.',
    )
    is_feast = models.BooleanField(
        'праздник',
        default=False,
        help_text='Праздничный день выделяется красным. Воскресенье определяется автоматически.',
    )
    note = models.TextField('примечание', blank=True)

    class Meta:
        verbose_name = 'день'
        verbose_name_plural = 'дни'
        ordering = ['date']

    def __str__(self) -> str:
        return f'{self.date:%d.%m.%Y} — {self.weekday_display}'

    @property
    def weekday(self) -> int:
        return self.date.weekday()

    @property
    def weekday_display(self) -> str:
        return WEEKDAY_NAMES[self.date.weekday()]

    @property
    def is_sunday(self) -> bool:
        return self.date.weekday() == 6

    @property
    def is_highlighted(self) -> bool:
        """Воскресные и праздничные дни выделяются красным."""
        return self.is_feast or self.is_sunday

    def clean(self) -> None:
        super().clean()
        if not (self.week_id and self.date):
            return
        if not (self.week.start_date <= self.date <= self.week.end_date):
            raise ValidationError({
                'date': (
                    f'Дата должна попадать в седмицу '
                    f'{self.week.start_date:%d.%m.%Y} – {self.week.end_date:%d.%m.%Y}.'
                ),
            })


class Service(models.Model):
    """Богослужение внутри дня: время и вид."""

    class Kind(models.TextChoices):
        LITURGY = 'liturgy', 'Литургия'
        VIGIL = 'vigil', 'Всенощное бдение'
        MATINS = 'matins', 'Утреня'
        VESPERS = 'vespers', 'Вечерня'
        COMPLINE = 'compline', 'Повечерие'
        MOLEBEN = 'moleben', 'Молебен'
        PANIKHIDA = 'panikhida', 'Панихида'
        ACATHIST = 'acathist', 'Акафист'
        BAPTISM = 'baptism', 'Крещение'
        WEDDING = 'wedding', 'Венчание'
        UNCTION = 'unction', 'Соборование'
        PROCESSION = 'procession', 'Крестный ход'
        OTHER = 'other', 'Другое'

    day = models.ForeignKey(
        Day,
        verbose_name='день',
        related_name='services',
        on_delete=models.CASCADE,
    )
    time = models.TimeField('время')
    kind = models.CharField(
        'вид богослужения',
        max_length=20,
        choices=Kind.choices,
        default=Kind.LITURGY,
    )
    title = models.CharField(
        'уточнение',
        max_length=200,
        blank=True,
        help_text='Необязательно: например, «с водосвятным молебном».',
    )
    note = models.TextField('примечание', blank=True)

    is_feast = models.BooleanField(
        'праздничное',
        default=False,
        help_text='Отметьте, если богослужение относится к праздничному дню. '
                  'Например, вечерня накануне праздника.',
    )

    class Meta:
        verbose_name = 'богослужение'
        verbose_name_plural = 'богослужения'
        ordering = ['time']

    def __str__(self) -> str:
        return f'{self.time:%H:%M} {self.get_kind_display()}'
