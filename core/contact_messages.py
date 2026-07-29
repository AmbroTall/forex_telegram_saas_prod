from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render

from .emails import send_contact_reply
from .models import ContactMessage


@staff_member_required
def message_list(request):
    contact_messages = ContactMessage.objects.all()
    return render(request, 'core/message_list.html', {
        'contact_messages': contact_messages,
        'unread_count': contact_messages.filter(is_read=False).count(),
    })


@staff_member_required
def message_detail(request, pk):
    contact_message = get_object_or_404(ContactMessage, pk=pk)
    if request.method == 'POST':
        body = request.POST.get('body', '').strip()
        if body:
            try:
                send_contact_reply(contact_message, body)
                contact_message.replies.create(sent_by=request.user, body=body)
                messages.success(request, 'Reply sent.')
            except Exception as exc:
                messages.error(request, f"Couldn't send reply: {exc}")
        return redirect('contact_message_detail', pk=pk)

    if not contact_message.is_read:
        contact_message.is_read = True
        contact_message.save(update_fields=['is_read'])

    return render(request, 'core/message_detail.html', {
        'contact_message': contact_message,
        'replies': contact_message.replies.select_related('sent_by'),
    })
