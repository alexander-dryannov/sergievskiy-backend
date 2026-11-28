# Generated migration for SiteSettings model.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='SiteSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('site_name', models.CharField(default='Сергиевский храм', help_text='Отображается в шапке сайта.', max_length=150, verbose_name='название храма (шапка)')),
                ('site_subtitle', models.CharField(blank=True, default='Приходской сайт', max_length=150, verbose_name='подзаголовок (шапка)')),
                ('site_icon', models.CharField(default='church', help_text='Название иконки Material Symbols.', max_length=50, verbose_name='иконка шапки')),
                ('site_logo', models.FileField(blank=True, help_text='Заменит иконку в шапке.', null=True, upload_to='site/logo/', verbose_name='логотип (изображение)')),
                ('hero_eyebrow', models.CharField(default='Приходская жизнь', max_length=100, verbose_name='подзаголовок hero')),
                ('hero_title', models.CharField(default='Сергиевский храм', max_length=200, verbose_name='заголовок hero')),
                ('hero_text', models.TextField(default='Дом молитвы и общины. Здесь вы найдёте расписание богослужений, новости прихода и возможность разделить служение с ближними.', verbose_name='текст hero')),
                ('hero_icon', models.CharField(default='church', help_text='Название иконки Material Symbols.', max_length=50, verbose_name='иконка hero')),
                ('hero_image', models.FileField(blank=True, help_text='Заменит иконку в hero-блоке.', null=True, upload_to='site/hero/', verbose_name='изображение hero')),
                ('hero_btn1_label', models.CharField(default='Расписание богослужений', max_length=100, verbose_name='первая кнопка (лейбл)')),
                ('hero_btn1_icon', models.CharField(default='event', max_length=50, verbose_name='первая кнопка (иконка)')),
                ('hero_btn1_link', models.CharField(default='/schedule', max_length=255, verbose_name='первая кнопка (ссылка)')),
                ('hero_btn2_label', models.CharField(default='Новости прихода', max_length=100, verbose_name='вторая кнопка (лейбл)')),
                ('hero_btn2_icon', models.CharField(default='arrow_forward', max_length=50, verbose_name='вторая кнопка (иконка)')),
                ('hero_btn2_link', models.CharField(default='/news', max_length=255, verbose_name='вторая кнопка (ссылка)')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='создан')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='обновлён')),
            ],
            options={
                'verbose_name': 'настройки сайта',
                'verbose_name_plural': 'настройки сайта',
            },
        ),
    ]
