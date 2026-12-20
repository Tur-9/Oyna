from celery import shared_task

from .maintenance import expire_due_matches, maintain_reservations


@shared_task
def release_expired_matches():
    return expire_due_matches()


@shared_task
def reservation_maintenance():
    maintain_reservations()
