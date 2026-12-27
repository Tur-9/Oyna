from celery import shared_task

from .maintenance import expire_due_matches, maintain_reservations


@shared_task
def release_expired_matches():
    return expire_due_matches()


@shared_task
def reservation_maintenance():
    maintain_reservations()


@shared_task
def release_expired_holds():
    from apps.payments.holds import release_expired_holds as release

    return release()


@shared_task
def generate_schedules():
    from apps.facilities.autoslots import generate_upcoming

    generate_upcoming()
