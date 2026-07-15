from django.contrib import admin
from .models import ContactMessage, SiteStats
admin.site.register(SiteStats)

@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ['name', 'email', 'created_at', 'is_read']
    list_filter = ['is_read']
    search_fields = ['name', 'email', 'message']
    actions = ['mark_read']

    def mark_read(self, request, queryset):
        queryset.update(is_read=True)
    mark_read.short_description = "Mark as read"

admin.site.site_header = "FX Pulse Admin"
admin.site.site_title = "FX Pulse"
admin.site.index_title = "Signal Management"
