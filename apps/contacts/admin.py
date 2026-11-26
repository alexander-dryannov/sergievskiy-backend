from django.contrib import admin

from apps.contacts.models import ContactEmail, ContactInfo, ContactPhone


class ContactPhoneInline(admin.TabularInline):
    model = ContactPhone
    extra = 1
    fields = ('kind', 'number', 'sort_order')


class ContactEmailInline(admin.TabularInline):
    model = ContactEmail
    extra = 1
    fields = ('kind', 'email', 'sort_order')


@admin.register(ContactInfo)
class ContactInfoAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'address')
    inlines = [ContactPhoneInline, ContactEmailInline]
    fieldsets = (
        (None, {'fields': ('address', 'yandex_map_iframe')}),
    )

    def has_add_permission(self, request):
        # Singleton: новая запись не нужна, если одна уже есть.
        return not ContactInfo.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
