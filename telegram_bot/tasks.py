from celery import shared_task

from .inbound import poll_updates
from .marketing import send_fomo_message


@shared_task
def send_fomo_message_task():
    return send_fomo_message()


@shared_task
def poll_updates_task():
    return poll_updates()
