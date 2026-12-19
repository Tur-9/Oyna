from celery import shared_task
from django.conf import settings
from django.core.management import call_command

from .maintenance import expire_due_matches, maintain_reservations


@shared_task
def release_expired_matches():
    return expire_due_matches()


@shared_task
def reservation_maintenance():
    maintain_reservations()


@shared_task
def extend_sample_schedules():
    if settings.PUBLIC_SAMPLE_SCHEDULES:
        call_command("seed_schedules")
