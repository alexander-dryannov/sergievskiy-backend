from django.contrib import admin
from django.utils.html import format_html

from apps.gallery.models import Album, GalleryItem


class GalleryItemInline(admin.TabularInline):
    model = GalleryItem
    extra = 0
    fields = (
        'kind', 'status', 'original_name', 'thumbnail',
        'width', 'height', 'duration', 'rotation', 'caption', 'ordering',
    )
    readonly_fields = ('status', 'width', 'height', 'duration')
    ordering = ('ordering', 'id')
    show_change_link = True


@admin.register(Album)
class AlbumAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'preview', 'is_published', 'ordering',
        'items_total', 'created_at',
    )
    list_filter = ('is_published',)
    search_fields = ('title', 'description')
    list_editable = ('is_published', 'ordering')
    ordering = ('ordering', '-created_at')
    inlines = [GalleryItemInline]
    readonly_fields = ('created_at', 'updated_at')

    @admin.display(description='обложка')
    def preview(self, obj: Album) -> str:
        cover = obj.effective_cover
        if cover and cover.thumbnail:
            return format_html(
                '<img src="{}" style="height:42px;border-radius:4px" />',
                cover.thumbnail.url,
            )
        return '—'

    @admin.display(description='файлов')
    def items_total(self, obj: Album) -> int:
        return obj.items.count()


@admin.register(GalleryItem)
class GalleryItemAdmin(admin.ModelAdmin):
    list_display = (
        'original_name', 'album', 'kind', 'status',
        'preview', 'width', 'height', 'duration', 'created_at',
    )
    list_filter = ('kind', 'status', 'album')
    search_fields = ('original_name', 'caption')
    autocomplete_fields = ('album',)
    readonly_fields = (
        'status', 'error_message', 'width', 'height', 'duration',
        'original', 'image', 'thumbnail', 'poster', 'hls_manifest',
        'hls_prefix', 'video_source', 'created_at', 'updated_at',
    )
    ordering = ('-created_at',)

    @admin.display(description='превью')
    def preview(self, obj: GalleryItem) -> str:
        file = obj.thumbnail or obj.poster or obj.image
        if file:
            return format_html(
                '<img src="{}" style="height:42px;border-radius:4px" />', file.url
            )
        return '—'
