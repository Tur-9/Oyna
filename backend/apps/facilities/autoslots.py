"""Turns a venue's working hours into bookable slots, one day at a time."""

from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Facility, Slot
from .schedule import ALMATY, accepting, day_bounds, local_today, overlaps, working_hours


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


def _day_slots(facility, day):
    start, end = day_bounds(day)
    return Slot.objects.filter(facility=facility, starts_at__gte=start, starts_at__lt=end)


def _plan(facility, day, now):
    """Return the slots to retire, the retired slots to restore and the intervals to create."""
    slots = list(_day_slots(facility, day))
    wanted = [(a, b) for a, b in grid(facility, day) if a > now] if is_automatic(facility) else []
    exact = set(wanted)
    retire = [
        slot for slot in slots
        if slot.generated and slot.is_published and slot.starts_at > now
        and (slot.starts_at, slot.ends_at) not in exact
    ]
    # Slots that stay in the schedule block any new interval that overlaps them.
    standing = [
        slot for slot in slots
        if not (slot.generated and not slot.is_published) and slot not in retire
    ]
    restore, create = [], []
    for start, end in wanted:
        if any(slot.starts_at < end and slot.ends_at > start for slot in standing):
            continue
        retired = next(
            (s for s in slots if s.generated and not s.is_published and (s.starts_at, s.ends_at) == (start, end)),
            None,
        )
        if retired:
            restore.append(retired)
        else:
            create.append((start, end))
    return retire, restore, create


def sync_day(facility_id, day, now=None):
    now = now or timezone.now()
    today = local_today()
    if not today <= day <= today + timedelta(days=settings.BOOKING_HORIZON_DAYS):
        return
    facility = Facility.objects.get(pk=facility_id)
    if not any(_plan(facility, day, now)):
        return
    with transaction.atomic():
        facility = Facility.objects.select_for_update().get(pk=facility_id)
        retire, restore, create = _plan(facility, day, now)
        for slot in retire:
            claims = slot.claims.all()
            if not claims:
                slot.delete()
            elif not any(claim.released_at is None for claim in claims):
                slot.is_published = False
                slot.save(update_fields=["is_published"])
        # A retired slot with an active booking stays, so recheck before adding over it.
        standing = _day_slots(facility, day).exclude(generated=True, is_published=False)
        for slot in restore:
            if not overlaps(standing, slot.starts_at, slot.ends_at).exists():
                slot.is_published = True
                slot.save(update_fields=["is_published"])
        for start, end in create:
            if not overlaps(standing, start, end).exists():
                Slot.objects.create(facility=facility, starts_at=start, ends_at=end, generated=True)


def resync(facility):
    """Apply changed hours or closing days to the days that already have generated slots."""
    days = {
        start.astimezone(ALMATY).date()
        for start in facility.slots.filter(generated=True, starts_at__gt=timezone.now()).values_list(
            "starts_at", flat=True
        )
    }
    for day in sorted(days):
        sync_day(facility.pk, day)


def generate_upcoming(days=14):
    """Keep the catalog's date filter accurate without waiting for a visitor to open a venue."""
    venues = Facility.objects.bookable().filter(bookings_enabled=True)
    today = local_today()
    for facility in venues:
        if is_automatic(facility):
            for offset in range(days):
                sync_day(facility.pk, today + timedelta(days=offset))
