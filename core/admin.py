from django.contrib import admin
from .models import ContactMessage, ContactReply, InboundEmail, InboundReply, SiteStats
admin.site.register(SiteStats)

class ContactReplyInline(admin.TabularInline):
    model = ContactReply
    extra = 0
    readonly_fields = ['sent_by', 'body', 'sent_at']
    can_delete = False

class InboundReplyInline(admin.TabularInline):
    model = InboundReply
    extra = 0
    readonly_fields = ['sent_by', 'body', 'sent_at']
    can_delete = False

@admin.register(InboundEmail)
class InboundEmailAdmin(admin.ModelAdmin):
    # Day-to-day triage happens in the /admin/inbox/ UI (core.inbox) — this
    # registration exists for raw_payload debugging when the webhook parser
    # guesses a Resend field name wrong.
    list_display = ['from_email', 'to_email', 'subject', 'received_at', 'is_read']
    list_filter = ['is_read']
    search_fields = ['from_email', 'to_email', 'subject', 'text_body']
    readonly_fields = ['message_id', 'from_email', 'from_name', 'to_email', 'subject',
                        'text_body', 'html_body', 'in_reply_to', 'raw_payload', 'received_at']
    inlines = [InboundReplyInline]

@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ['name', 'email', 'created_at', 'is_read']
    list_filter = ['is_read']
    search_fields = ['name', 'email', 'message']
    actions = ['mark_read']
    inlines = [ContactReplyInline]

    def mark_read(self, request, queryset):
        queryset.update(is_read=True)
    mark_read.short_description = "Mark as read"

admin.site.site_header = "FX Pulse Admin"
admin.site.site_title = "FX Pulse"
admin.site.index_title = "Signal Management"
