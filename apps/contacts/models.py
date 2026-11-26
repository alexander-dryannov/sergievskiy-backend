from django.db import models


class ContactPhone(models.Model):
    """Номер телефона контакта."""

    contact = models.ForeignKey(
        'ContactInfo',
        verbose_name='контакты',
        related_name='phones',
        on_delete=models.CASCADE,
    )
    kind = models.CharField(
        'чей номер',
        max_length=50,
        blank=True,
        help_text='Например: Главный храм, Служба милосердия',
    )
    number = models.CharField('номер', max_length=30)
    sort_order = models.IntegerField('порядок', default=0)

    class Meta:
        verbose_name = 'телефон'
        verbose_name_plural = 'телефоны'
        ordering = ['sort_order', 'kind', 'number']

    def __str__(self) -> str:
        return f'{self.kind}: {self.number}' if self.kind else self.number


class ContactEmail(models.Model):
    """Email контакта."""

    contact = models.ForeignKey(
        'ContactInfo',
        verbose_name='контакты',
        related_name='emails',
        on_delete=models.CASCADE,
    )
    kind = models.CharField(
        'чей email',
        max_length=50,
        blank=True,
        help_text='Например: Канцелярия, Пресс-служба',
    )
    email = models.EmailField('email')
    sort_order = models.IntegerField('порядок', default=0)

    class Meta:
        verbose_name = 'email'
        verbose_name_plural = 'email'
        ordering = ['sort_order', 'kind', 'email']

    def __str__(self) -> str:
        return f'{self.kind}: {self.email}' if self.kind else self.email


class ContactInfo(models.Model):
    """Единственная запись контактов храма (singleton)."""

    address = models.CharField('адрес храма', max_length=300, blank=True)
    yandex_map_iframe = models.TextField(
        'код вставки Яндекс.Карты',
        blank=True,
        help_text='Вставьте iframe-код из конструктора карт Яндекс',
    )

    class Meta:
        verbose_name = 'контактная информация'
        verbose_name_plural = 'контактная информация'

    def __str__(self) -> str:
        return 'Контакты храма'

