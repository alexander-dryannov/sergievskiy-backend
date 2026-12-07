from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.core.models import SiteSettings, User


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    ordering = ('-updated_at',)
    fieldsets = (
        ('Шапка сайта', {
            'fields': ('site_name', 'site_subtitle', 'site_icon', 'site_logo'),
        }),
        ('Hero-блок на главной', {
            'fields': (
                'hero_eyebrow', 'hero_title', 'hero_text',
                'hero_icon', 'hero_image',
                'hero_image_shape', 'hero_image_crop', 'hero_image_fit',
            ),
        }),
        ('Кнопки hero', {
            'fields': (
                'hero_btn1_label', 'hero_btn1_icon', 'hero_btn1_link',
                'hero_btn2_label', 'hero_btn2_icon', 'hero_btn2_link',
            ),
        }),
        ('Обслуживание', {
            'description': 'Режим «Ведутся работы»: все незалогиненные и обычные пользователи увидят заглушку. Администраторы сохраняют доступ.',
            'fields': ('maintenance_mode',),
        }),
        ('Статистика', {'fields': ('created_at', 'updated_at', 'auth_invalid_before')}),
    )
    readonly_fields = ('created_at', 'updated_at', 'auth_invalid_before')

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ('-created_at',)
    list_display = ('email', 'first_name', 'last_name', 'role', 'is_active', 'created_at')
    list_filter = ('role', 'is_active', 'is_staff')
    search_fields = ('email', 'first_name', 'last_name')
    readonly_fields = ('created_at', 'updated_at', 'last_login')

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Профиль', {'fields': ('first_name', 'last_name')}),
        ('Роли и доступ', {
            'fields': ('role', 'is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
        }),
        ('Статистика', {'fields': ('last_login', 'created_at', 'updated_at')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'first_name', 'password1', 'password2', 'role'),
        }),
    )
