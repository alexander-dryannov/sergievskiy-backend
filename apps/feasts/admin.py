from django.contrib import admin

from apps.feasts.models import Feast


@admin.register(Feast)
class FeastAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'kind', 'start_date', 'end_date', 'is_published',
        'priority', 'image_status', 'updated_at',
    )
    list_filter = (
        'kind', 'importance', 'is_published', 'image_status', 'start_date',
    )
    search_fields = ('title', 'lead', 'body')
    readonly_fields = ('created_at', 'updated_at', 'image_width', 'image_height')
    date_hierarchy = 'start_date'
    ordering = ('-start_date', '-created_at')

    fieldsets = (
        (None, {
            'fields': (
                'title', 'kind', 'importance', 'priority',
                'lead', 'body',
            ),
        }),
        ('Даты', {
            'fields': ('start_date', 'end_date'),
            'description': 'Для однодневного праздника оставьте дату '
                           'окончания пустой — она совпадёт с началом.',
        }),
        ('Картинка', {
            'fields': (
                'image_original', 'image', 'image_status',
                'image_shape', 'image_position', 'page_image_position',
                'image_alt', 'image_width', 'image_height',
            ),
        }),
        ('Ссылка', {'fields': ('link_url', 'link_label')}),
        ('Публикация', {'fields': ('is_published', 'author')}),
        ('Служебное', {'fields': ('created_at', 'updated_at')}),
    )
