from django.contrib import admin

from apps.clergy.models import AwardEntry, ClergyMember, EducationEntry, MemberRole


class MemberRoleInline(admin.TabularInline):
    model = MemberRole
    extra = 1


class EducationEntryInline(admin.TabularInline):
    model = EducationEntry
    extra = 1


class AwardEntryInline(admin.TabularInline):
    model = AwardEntry
    extra = 1


@admin.register(ClergyMember)
class ClergyMemberAdmin(admin.ModelAdmin):
    list_display = (
        'last_name', 'first_name', 'rank', 'position',
        'is_published', 'sort_order', 'photo_status', 'created_at',
    )
    list_filter = ('is_published', 'rank', 'photo_status')
    search_fields = ('last_name', 'first_name', 'patronymic', 'position')
    readonly_fields = ('created_at', 'updated_at')
    ordering = ('sort_order', 'last_name')
    inlines = [MemberRoleInline, EducationEntryInline, AwardEntryInline]

    fieldsets = (
        (None, {'fields': ('rank', 'last_name', 'first_name', 'patronymic', 'position')}),
        ('Фото', {'fields': ('photo_original', 'photo', 'photo_avatar', 'photo_status')}),
        ('Служение', {'fields': ('deanery', 'current_position', 'temple', 'city', 'street', 'house_number')}),
        ('Биография', {'fields': ('biography',)}),
        ('Образование', {'fields': ('secular_education_level',)}),
        ('Хиротонии', {
            'fields': (
                ('deacon_ordination_date', 'deacon_ordination_bishop', 'deacon_ordination_temple'),
                ('priest_ordination_date', 'priest_ordination_bishop', 'priest_ordination_temple'),
            ),
        }),
        ('Личные данные', {'fields': ('name_day', 'birth_date')}),
        ('Публикация', {'fields': ('is_published', 'sort_order', 'created_at', 'updated_at')}),
    )


@admin.register(MemberRole)
class MemberRoleAdmin(admin.ModelAdmin):
    list_display = ('title', 'member', 'sort_order')
    list_filter = ('member',)
    search_fields = ('title',)


@admin.register(EducationEntry)
class EducationEntryAdmin(admin.ModelAdmin):
    list_display = ('year', 'institution', 'specialty', 'kind', 'member', 'sort_order')
    list_filter = ('kind', 'member')
    search_fields = ('institution', 'specialty')


@admin.register(AwardEntry)
class AwardEntryAdmin(admin.ModelAdmin):
    list_display = ('year', 'title', 'member', 'sort_order')
    list_filter = ('member',)
    search_fields = ('title',)
