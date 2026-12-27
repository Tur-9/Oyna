"""What a venue owner does with the schedule outside the public booking flow."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts.serializers import StrictSerializer
from apps.facilities.idempotency import fingerprint, remember, replay, request_key
from apps.facilities.management_api import OwnerView, parsed
from apps.facilities.models import ClaimKind, Facility, SlotClaim, VerificationStatus
from apps.facilities.schedule import ALMATY, day_bounds, local_today
from apps.facilities.scheduling_service import approved_owner, facility_lock, owner_lock, save_interval
from apps.facilities.serializers import WriteDateTime
from apps.operations.notifications import audit
from config.errors import DomainError

from .models import Booking, BookingSource, BookingStatus
from .representation import booking_data
from .services import release_booking, snapshot


class ManualInput(StrictSerializer):
    starts_at = WriteDateTime()
    ends_at = WriteDateTime()
    customer_name = serializers.CharField(max_length=80)
    customer_phone = serializers.RegexField(r"\A[0-9+() -]{0,32}\Z", required=False, allow_blank=True)
    price_kzt = serializers.IntegerField(min_value=0, max_value=2**31 - 1)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=500)
    source = serializers.ChoiceField(choices=BookingSource.values)


class OwnerCancelInput(StrictSerializer):
    pass


def check_times(starts_at, ends_at):
    start, end = starts_at.astimezone(ALMATY), ends_at.astimezone(ALMATY)
    # Closing at midnight is the next date, so allow that one instant.
    if ends_at <= starts_at or (end - timedelta(minutes=1)).date() != start.date():
        raise serializers.ValidationError({"ends_at": ["Choose an end time later on the same day."]})
    if start < day_bounds(local_today())[0]:
        raise serializers.ValidationError({"starts_at": ["Choose today or a future date."]})


def fields_from(data):
    names = {"customer_name", "customer_phone", "comment", "source"}
    values = {name: value for name, value in data.items() if name in names}
    if "price_kzt" in data:
        values["total_price_kzt"] = data["price_kzt"]
    return values


def manager(owner_id):
    owner = owner_lock(owner_id)
    approved_owner(owner)
    return owner


@transaction.atomic
def create_manual(owner_id, facility_id, data, key):
    lookup = {"actor_id": owner_id, "operation": "create_manual_booking", "key": request_key(key)}
    digest = fingerprint({"facility": str(facility_id), **data})
    manager(owner_id)
    venue = facility_lock(owner_id, facility_id)
    if cached := replay(lookup, digest):
        return cached
    check_times(data["starts_at"], data["ends_at"])
    claim = SlotClaim(
        facility=venue, kind=ClaimKind.MANUAL, starts_at=data["starts_at"], ends_at=data["ends_at"]
    )
    save_interval(claim)
    booking = Booking.objects.create(
        claim=claim, created_by_id=owner_id, venue_snapshot=snapshot(venue), **fields_from(data)
    )
    return remember(lookup, digest, booking_data(booking, timezone.now(), owner_view=True), 201)


def locked_booking(owner_id, booking_id):
    manager(owner_id)
    query = Booking.objects.filter(claim__facility__owner_id=owner_id)
    reference = get_object_or_404(query.select_related("claim"), pk=booking_id)
    facility_lock(owner_id, reference.claim.facility_id)
    booking = Booking.objects.select_for_update().get(pk=reference.pk)
    booking.claim = SlotClaim.objects.select_for_update().get(pk=booking.claim_id)
    return booking


@transaction.atomic
def change_manual(owner_id, booking_id, data):
    booking = locked_booking(owner_id, booking_id)
    if not booking.created_by_id:
        raise DomainError(
            409, "INVALID_TRANSITION", "Only bookings you added can be edited. A customer's booking can be cancelled."
        )
    if booking.status != BookingStatus.CONFIRMED:
        raise DomainError(409, "INVALID_TRANSITION", "A cancelled booking cannot be changed.")
    claim = booking.claim
    starts_at = data.get("starts_at", claim.starts_at)
    ends_at = data.get("ends_at", claim.ends_at)
    if (starts_at, ends_at) != (claim.starts_at, claim.ends_at):
        check_times(starts_at, ends_at)
        previous = f"{claim.starts_at.astimezone(ALMATY):%Y-%m-%d %H:%M}"
        claim.starts_at, claim.ends_at = starts_at, ends_at
        save_interval(claim)
        audit(
            booking.created_by, "BOOKING_RESCHEDULED", "booking", booking.pk, previous,
            f"{starts_at.astimezone(ALMATY):%Y-%m-%d %H:%M}", "Owner changed a manual booking.",
        )
    values = fields_from(data)
    for name, value in values.items():
        setattr(booking, name, value)
    if values:
        booking.save(update_fields=list(values))
    return booking_data(booking, timezone.now(), owner_view=True)


@transaction.atomic
def cancel_by_owner(owner_id, booking_id):
    booking = locked_booking(owner_id, booking_id)
    now = timezone.now()
    if booking.status == BookingStatus.CONFIRMED:
        if booking.match_id:
            raise DomainError(409, "INVALID_TRANSITION", "A confirmed group match cannot be cancelled here.")
        if not booking.created_by_id and booking.claim.ends_at <= now:
            raise DomainError(409, "INVALID_TRANSITION", "A completed booking stays in the history.")
        release_booking(booking, booking.claim, now)
    return booking_data(booking, now, owner_view=True)


def totals(queryset):
    row = queryset.aggregate(count=Count("pk"), value=Sum("total_price_kzt"))
    return {"count": row["count"], "value": row["value"] or 0}


def statistics(owner_id):
    now = timezone.now()
    venues = list(Facility.objects.filter(owner_id=owner_id).order_by("name", "pk"))
    # The owner's own matches took the time but nothing was paid for the field, so they are counted apart.
    every = Booking.objects.filter(claim__facility__owner_id=owner_id)
    bookings = every.exclude(player_id=owner_id)
    confirmed = Q(status=BookingStatus.CONFIRMED)
    counts = {
        "upcoming": Count("pk", filter=confirmed & Q(claim__ends_at__gt=now)),
        "completed": Count("pk", filter=confirmed & Q(claim__ends_at__lte=now)),
        "cancelled": Count("pk", filter=Q(status=BookingStatus.CANCELLED)),
        "value": Sum("total_price_kzt", filter=confirmed),
    }
    per_venue = {
        row["claim__facility_id"]: row
        for row in bookings.values("claim__facility_id").annotate(**counts).order_by()
    }
    overall = bookings.aggregate(**counts)
    kept = bookings.filter(confirmed)
    # Online means booked by a player on Oyna. Manual entries keep the source the owner chose.
    online, manual = kept.filter(created_by__isnull=True), kept.filter(created_by__isnull=False)

    def row(values):
        return {name: (values or {}).get(name) or 0 for name in counts}

    return {
        "facilities_total": len(venues),
        "facilities_active": sum(
            venue.is_active and venue.verification_status == VerificationStatus.APPROVED for venue in venues
        ),
        **row(overall),
        "online": totals(online),
        "manual": totals(manual),
        "manual_online": totals(manual.filter(source=BookingSource.ONLINE)),
        "manual_offline": totals(manual.filter(source=BookingSource.OFFLINE)),
        # Simulated checkouts. None of this is income.
        "demo": totals(kept.filter(is_demo=True)),
        "own_matches": every.filter(confirmed, player_id=owner_id).count(),
        "facilities": [
            {"id": str(venue.pk), "name": venue.name, **row(per_venue.get(venue.pk))} for venue in venues
        ],
    }


class ManualBookings(OwnerView):
    def post(self, request, pk):
        body, status = create_manual(
            request.user.pk, pk, parsed(ManualInput, request.data), request.headers.get("Idempotency-Key", "")
        )
        return Response(body, status=status)


class OwnerBookingDetail(OwnerView):
    def patch(self, request, pk):
        return Response(change_manual(request.user.pk, pk, parsed(ManualInput, request.data, partial=True)))


class OwnerBookingCancel(OwnerView):
    def post(self, request, pk):
        parsed(OwnerCancelInput, request.data)
        return Response(cancel_by_owner(request.user.pk, pk))


class OwnerStatistics(OwnerView):
    def get(self, request):
        approved_owner(request.user)
        return Response(statistics(request.user.pk))
