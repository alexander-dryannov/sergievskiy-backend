from django.contrib import admin

from apps.news.models import NewsComment, NewsPost


@admin.register(NewsPost)
class NewsPostAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'is_published', 'is_pinned', 'allow_comments',
        'cover_status', 'published_at', 'created_at',
    )
    list_filter = ('is_published', 'is_pinned', 'allow_comments', 'cover_status')
    search_fields = ('title', 'lead')
    readonly_fields = ('created_at', 'updated_at', 'cover_width', 'cover_height')
    ordering = ('-is_pinned', '-published_at')

    fieldsets = (
        (None, {'fields': ('title', 'lead', 'body')}),
        ('Обложка', {
            'fields': ('cover_original', 'cover', 'cover_thumb',
                       'cover_status', 'cover_width', 'cover_height'),
        }),
        ('Публикация', {
            'fields': ('is_published', 'published_at', 'is_pinned',
                       'allow_comments', 'author'),
        }),
        ('Служебное', {'fields': ('created_at', 'updated_at')}),
    )


@admin.register(NewsComment)
class NewsCommentAdmin(admin.ModelAdmin):
    list_display = ('id', 'post', 'author', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('text', 'author__email', 'post__title')
    readonly_fields = ('created_at',)
    actions = ['publish_comments', 'block_comments']

    @admin.action(description='Опубликовать выбранные')
    def publish_comments(self, request, queryset):
        queryset.update(status=NewsComment.Status.PUBLISHED)

    @admin.action(description='Заблокировать выбранные')
    def block_comments(self, request, queryset):
        queryset.update(status=NewsComment.Status.BLOCKED)
