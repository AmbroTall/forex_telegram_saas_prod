from django.db import models
from django.utils import timezone

class SiteStats(models.Model):
    label = models.CharField(max_length=50, default='main')
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name = 'Site Statistics'
    def __str__(self):
        return f"Stats (updated {self.updated_at})"

class ContactMessage(models.Model):
    """Persisted copy of every Contact-Us submission — send_contact_notification
    emails support@ but that's fire-and-forget, this is what the admin
    dashboard reads to show 'messages from clients'."""
    name = models.CharField(max_length=100)
    email = models.EmailField()
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} <{self.email}> — {self.created_at:%Y-%m-%d}"

class ContactReply(models.Model):
    """An outgoing reply typed into the admin messages UI
    (core.contact_messages.message_detail), tied to the ContactMessage it
    answers so the thread view shows both directions, not just the
    submission."""
    message = models.ForeignKey(ContactMessage, on_delete=models.CASCADE, related_name='replies')
    sent_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True)
    body = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sent_at']

    def __str__(self):
        return f"Reply to {self.message.email} at {self.sent_at:%Y-%m-%d %H:%M}"

class InboundEmail(models.Model):
    """A message received at one of our mailboxes (support@, billing@, etc.)
    via Resend's inbound webhook — see core.inbound_webhook. Previously the
    only way to see these was Resend's own dashboard; raw_payload is kept in
    full so a wrong guess at Resend's field names in the webhook parser
    never loses data, only display."""
    message_id = models.CharField(max_length=255, unique=True, blank=True, null=True)
    from_email = models.EmailField()
    from_name = models.CharField(max_length=255, blank=True)
    to_email = models.EmailField(blank=True)
    subject = models.CharField(max_length=500, blank=True)
    text_body = models.TextField(blank=True)
    html_body = models.TextField(blank=True)
    in_reply_to = models.CharField(max_length=255, blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    received_at = models.DateTimeField(default=timezone.now)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ['-received_at']

    def __str__(self):
        return f"{self.from_email} — {self.subject} ({self.received_at:%Y-%m-%d})"

class InboundReply(models.Model):
    """An outgoing reply typed into the inbox UI (core.inbox.inbox_detail),
    kept alongside the InboundEmail it answers so the thread view shows
    both directions, not just what came in."""
    email = models.ForeignKey(InboundEmail, on_delete=models.CASCADE, related_name='replies')
    sent_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True)
    body = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sent_at']

    def __str__(self):
        return f"Reply to {self.email.from_email} at {self.sent_at:%Y-%m-%d %H:%M}"
