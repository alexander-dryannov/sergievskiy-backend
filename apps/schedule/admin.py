from django.contrib import admin

from apps.schedule.models import Day, Service, Week


class DayInline(admin.TabularInline):
    model = Day
    extra = 0
    fields = ('date', 'dedication', 'is_feast', 'note')
    readonly_fields = ('date',)
    ordering = ('date',)
    show_change_link = True


class ServiceInline(admin.TabularInline):
    model = Service
    extra = 0
    fields = ('time', 'kind', 'title', 'note', 'is_feast')
    ordering = ('time',)


@admin.register(Week)
class WeekAdmin(admin.ModelAdmin):
    list_display = (
        'start_date', 'end_date', 'title', 'days_count',
        'is_published',
    )
    list_filter = ('is_published',)
    search_fields = ('title', 'note')
    date_hierarchy = 'start_date'
    inlines = [DayInline]
    actions = ['restore_days']

    @admin.display(description='дней')
    def days_count(self, obj: Week) -> int:
        return obj.days.count()

    @admin.action(description='Создать недостающие дни седмицы')
    def restore_days(self, request, queryset):
        total = 0
        for week in queryset:
            before = week.days.count()
            week.sync_days()
            total += week.days.count() - before
        self.message_user(request, f'Создано дней: {total}.')


@admin.register(Day)
class DayAdmin(admin.ModelAdmin):
    list_display = (
        'date', 'weekday_display', 'dedication',
        'is_feast', 'is_sunday', 'services_count', 'week',
    )
    list_filter = ('is_feast', 'week__is_published')
    search_fields = ('dedication', 'note', 'week__title')
    list_select_related = ('week',)
    date_hierarchy = 'date'
    inlines = [ServiceInline]
    fieldsets = (
        (None, {'fields': ('week', 'date')}),
        ('Содержание', {'fields': ('dedication', 'is_feast', 'note')}),
    )
    readonly_fields = ('date',)

    @admin.display(description='богослужений')
    def services_count(self, obj: Day) -> int:
        return obj.services.count()


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ('day', 'time', 'kind', 'title', 'is_feast')
    list_filter = ('kind', 'is_feast')
    search_fields = ('title', 'note', 'day__dedication')
    list_select_related = ('day',)
    ordering = ('-day__date', 'time')
