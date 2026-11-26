from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('contacts', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='contactinfo',
            name='map_lat',
            field=models.DecimalField(
                blank=True, decimal_places=6, max_digits=9, null=True,
                help_text='Для OpenStreetMap: широта (например, 55.755826)',
                verbose_name='широта',
            ),
        ),
        migrations.AddField(
            model_name='contactinfo',
            name='map_lng',
            field=models.DecimalField(
                blank=True, decimal_places=6, max_digits=9, null=True,
                help_text='Для OpenStreetMap: долгота (например, 37.617300)',
                verbose_name='долгота',
            ),
        ),
        migrations.AddField(
            model_name='contactinfo',
            name='map_provider',
            field=models.CharField(
                blank=True,
                choices=[
                    ('', 'Без карты'),
                    ('yandex', 'Яндекс.Карта (iframe)'),
                    ('osm', 'OpenStreetMap (Leaflet)'),
                ],
                default='',
                help_text='Способ показа карты на публичной странице.',
                max_length=10,
                verbose_name='карта',
            ),
        ),
        migrations.AddField(
            model_name='contactinfo',
            name='map_zoom',
            field=models.PositiveSmallIntegerField(
                default=16,
                help_text='Для OpenStreetMap: масштаб карты (1–19)',
                verbose_name='масштаб',
            ),
        ),
    ]
