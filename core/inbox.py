from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render

from .emails import send_inbox_reply
from .models import InboundEmail


@staff_member_required
def inbox_list(request):
    emails = InboundEmail.objects.all()
    return render(request, 'core/inbox_list.html', {
        'emails': emails,
        'unread_count': emails.filter(is_read=False).count(),
    })


@staff_member_required
def inbox_detail(request, pk):
    email = get_object_or_404(InboundEmail, pk=pk)
    if request.method == 'POST':
        body = request.POST.get('body', '').strip()
        if body:
            try:
                send_inbox_reply(email, body)
                email.replies.create(sent_by=request.user, body=body)
                messages.success(request, 'Reply sent.')
            except Exception as exc:
                messages.error(request, f"Couldn't send reply: {exc}")
        return redirect('inbox_detail', pk=pk)

    if not email.is_read:
        email.is_read = True
        email.save(update_fields=['is_read'])

    return render(request, 'core/inbox_detail.html', {
        'email': email,
        'replies': email.replies.select_related('sent_by'),
    })
