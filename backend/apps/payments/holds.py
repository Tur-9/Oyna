"""Expiry of unpaid demo reservations. Kept import-light so booking code can call it."""

from django.db import transaction
from django.utils import timezone

from apps.facilities.models import SlotClaim

from .models import DemoCheckout, DemoState


@transaction.atomic
def release_expired_holds(facility_id=None):
    now = timezone.now()
    due = DemoCheckout.objects.filter(state=DemoState.HELD, expires_at__lte=now)
    if facility_id:
        due = due.filter(claim__facility_id=facility_id)
    # A row that is being paid right now stays locked and is left to that request.
    rows = list(due.select_for_update(of=("self",), skip_locked=True).values_list("pk", "claim_id"))
    if rows:
        DemoCheckout.objects.filter(pk__in=[pk for pk, _ in rows]).update(state=DemoState.EXPIRED)
        SlotClaim.objects.filter(pk__in=[claim for _, claim in rows], released_at__isnull=True).update(
            released_at=now
        )
    return len(rows)
