"""Turns a venue's working hours into bookable slots, one day at a time."""

from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from .models import Facility, Slot, SlotClaim
from .schedule import ALMATY, accepting, day_bounds, local_today, working_hours


def is_automatic(facility):
    return facility.auto_schedule or (settings.DEMO_BOOKING and facility.owner_id is None)


def grid(facility, day):
    if not accepting(facility, day):
        return []
    opens_at, closes_at = working_hours(facility)
    step = timedelta(minutes=facility.slot_minutes)
    start = datetime.combine(day, opens_at, ALMATY)
    closing = datetime.combine(day, closes_at, ALMATY)
    intervals = []
    while start + step <= closing:
        intervals.append((start, start + step))
        start += step
    return intervals


def _load(facility, days):
    start, _ = day_bounds(min(days))
    _, end = day_bounds(max(days))
    claims = SlotClaim.objects.filter(slot_id=OuterRef("pk"))
    slots = Slot.objects.filter(facility=facility, starts_at__gte=start, starts_at__lt=end).annotate(
        claimed=Exists(claims),
        active=Exists(claims.filter(released_at__isnull=True)),
    )
    by_day = {day: [] for day in days}
    for slot in slots:
        by_day.get(slot.starts_at.astimezone(ALMATY).date(), []).append(slot)
    return by_day


def _plan(facility, days, now):
    """Return the slots to retire, the retired slots to restore and the intervals to create."""
    retire, restore, create = [], [], []
    automatic = is_automatic(facility)
    for day, slots in _load(facility, days).items():
        wanted = [(a, b) for a, b in grid(facility, day) if a > now] if automatic else []
        exact = set(wanted)
        # A slot with a live booking or hold stays where it is until that claim ends.
        leaving = {
            slot.pk: slot for slot in slots
            if slot.generated and slot.is_published and not slot.active and slot.starts_at > now
            and (slot.starts_at, slot.ends_at) not in exact
        }
        # Slots that stay in the schedule block any new interval that overlaps them.
        standing = [s for s in slots if not (s.generated and not s.is_published) and s.pk not in leaving]
        retired = {(s.starts_at, s.ends_at): s for s in slots if s.generated and not s.is_published}
        retire.extend(leaving.values())
        for start, end in wanted:
            if any(slot.starts_at < end and slot.ends_at > start for slot in standing):
                continue
            if (start, end) in retired:
                restore.append(retired[start, end])
            else:
                create.append((start, end))
    return retire, restore, create


def sync_days(facility_id, days, now=None):
    now = now or timezone.now()
    today = local_today()
    last = today + timedelta(days=settings.BOOKING_HORIZON_DAYS)
    days = sorted({day for day in days if today <= day <= last})
    if not days:
        return
    # Look without a lock first, so that reading a calendar normally writes nothing.
    if not any(_plan(Facility.objects.get(pk=facility_id), days, now)):
        return
    with transaction.atomic():
        facility = Facility.objects.select_for_update().get(pk=facility_id)
        retire, restore, create = _plan(facility, days, now)
        # A slot that anything still points at is kept as history, never deleted.
        unused = [slot.pk for slot in retire if not slot.claimed]
        Slot.objects.filter(pk__in=unused).delete()
        Slot.objects.filter(pk__in=[s.pk for s in retire if s.claimed]).update(
            is_published=False
        )
        Slot.objects.filter(pk__in=[s.pk for s in restore]).update(is_published=True)
        Slot.objects.bulk_create(
            [Slot(facility=facility, starts_at=a, ends_at=b, generated=True) for a, b in create]
        )


def sync_day(facility_id, day, now=None):
    sync_days(facility_id, [day], now)


def sync_listed_day(facilities, day):
    """Fill one day for a filtered list, so a date search does not wait for the background worker."""
    automatic = Q(auto_schedule=True)
    if settings.DEMO_BOOKING:
        automatic |= Q(owner__isnull=True)
    for pk in facilities.filter(automatic, bookings_enabled=True).values_list("pk", flat=True):
        sync_day(pk, day)


def resync(facility):
    """Apply changed hours or closing days to the days that already have generated slots."""
    starts = facility.slots.filter(generated=True, starts_at__gt=timezone.now()).values_list(
        "starts_at", flat=True
    )
    sync_days(facility.pk, {start.astimezone(ALMATY).date() for start in starts})


def generate_upcoming():
    """Keep the catalog's date filter accurate without waiting for a visitor to open a venue."""
    today = local_today()
    days = [today + timedelta(days=offset) for offset in range(settings.BOOKING_HORIZON_DAYS + 1)]
    for facility in Facility.objects.bookable().filter(bookings_enabled=True):
        if is_automatic(facility):
            sync_days(facility.pk, days)
