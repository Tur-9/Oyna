from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.timezone import now as business_now

from apps.accounts.capabilities import can_book, require_play
from apps.accounts.models import Role, User
from apps.facilities.idempotency import fingerprint, remember, replay, request_key
from apps.facilities.models import ClaimKind, Facility, Slot, SlotClaim
from apps.facilities.schedule import ALMATY, accepting, active_claims, overlaps, slot_price, validate_interval
from apps.facilities.scheduling_service import facility_lock, owner_lock, save_interval, slot_conflict
from apps.facilities.serializers import safe_photos
from apps.operations.models import NoticeKind
from apps.operations.notifications import notify
from apps.payments.holds import release_expired_holds
from config.errors import DomainError

from .models import Booking, BookingStatus
from .representation import CANCELLATION_WINDOW, booking_data


def player_lock(player_id):
    player = User.objects.select_for_update(no_key=True).get(pk=player_id)
    if not player.is_active or player.role != Role.PLAYER:
        raise DomainError(403, "FORBIDDEN", "A player account is required to manage reservations.")


def has_records(user):
    """Whether the account already booked or joined something it may still need to see or cancel."""
    from apps.community.models import Membership, MembershipRequest
    from apps.matches.models import Participation, PlayerSeat
    from apps.payments.models import DemoCheckout, Payment
    from apps.splits.models import SplitShare
    from apps.tournaments.models import Entry

    models = (
        Booking, DemoCheckout, Payment, Participation, PlayerSeat, SplitShare, Membership, MembershipRequest, Entry,
    )
    return any(model.objects.filter(player_id=user.pk).exists() for model in models)


def booker_lock(user_id):
    """Lock an account that is about to book or pay for something new."""
    user = User.objects.select_for_update(no_key=True).get(pk=user_id)
    if user.is_active:
        require_play(user)
    if not user.is_active or not can_book(user):
        raise DomainError(403, "FORBIDDEN", "A player account is required to manage reservations.")


def record_lock(user_id):
    """Lock an account that is cancelling something of its own, which its role does not take away."""
    user = User.objects.select_for_update(no_key=True).get(pk=user_id)
    if not user.is_active or not (can_book(user) or has_records(user)):
        raise DomainError(403, "FORBIDDEN", "A player account is required to manage reservations.")


def participant_lock(user_id):
    """Serialize what a player or a venue owner does with matches. The caller decides what is allowed."""
    user = User.objects.select_for_update(no_key=True).get(pk=user_id)
    if not user.is_active or user.role == Role.ADMIN:
        raise DomainError(403, "FORBIDDEN", "A player account is required to manage reservations.")
    return user


def venue_lock(facility_id):
    # Ownership is immutable in the current API. Follow the scheduling write order.
    venue = get_object_or_404(Facility.objects.only("owner_id"), pk=facility_id)
    if venue.owner_id is None:
        # Directory listings have no operator account to serialize on.
        return get_object_or_404(Facility.objects.select_for_update(), pk=facility_id)
    owner_lock(venue.owner_id)
    return facility_lock(venue.owner_id, facility_id)


def snapshot(venue):
    photo = next(safe_photos(venue), None)
    return {
        "name": venue.name,
        "address": venue.address,
        "city": venue.city.name,
        "cover_photo_url": photo.url if photo else None,
        "is_sample": venue.is_sample,
    }


def reservable_slot(player_id, data, now, *, own=False):
    """The slot someone may take. `own` is the owner opening a match on their field, the one way onto it."""
    reference = get_object_or_404(Slot.objects.only("facility_id"), pk=data["slot_id"])
    venue = venue_lock(reference.facility_id)
    if own and venue.owner_id != player_id:
        raise DomainError(404, "NOT_FOUND", "This facility is not available.")
    if not own and venue.owner_id == player_id:
        raise DomainError(
            403, "OWN_VENUE", "You cannot book your own venue. Add an offline booking in your workspace."
        )
    release_expired_holds(venue.pk)
    if not Facility.objects.bookable().filter(pk=venue.pk).exists():
        raise DomainError(404, "NOT_FOUND", "This facility is not available.")
    slot = get_object_or_404(Slot.objects.select_for_update(), pk=reference.pk, facility=venue)
    slot.facility = venue
    slots = [slot]
    for _ in range(data.get("slot_count", 1) - 1):
        following = (
            Slot.objects.select_for_update()
            .filter(facility=venue, starts_at=slots[-1].ends_at, is_published=True)
            .first()
        )
        if following is None:
            raise slot_conflict("These hours are not all available. Choose another time.")
        following.facility = venue
        slots.append(following)
    ends_at = slots[-1].ends_at
    validate_interval(venue, slot.starts_at, ends_at, now=now)
    if not accepting(venue, slot.starts_at.astimezone(ALMATY).date()):
        raise slot_conflict("This venue is not taking bookings for that day.")
    if not slot.is_published or overlaps(active_claims(venue.pk), slot.starts_at, ends_at).exists():
        raise slot_conflict("This time is no longer available. Choose another slot.")
    total = sum(slot_price(item)[1] for item in slots)
    if "expected_total_price_kzt" in data and data["expected_total_price_kzt"] != total:
        raise DomainError(
            409,
            "PRICE_CHANGED",
            "The price changed. Review the updated total before confirming.",
            fields={"total_price_kzt": [str(total)]},
        )
    return venue, slot, total, ends_at


def confirm_booking(claim, player_id, total, venue, *, is_demo=False):
    booking = Booking.objects.create(
        claim=claim, player_id=player_id, total_price_kzt=total, venue_snapshot=snapshot(venue),
        is_demo=is_demo,
    )
    notify(
        [player_id], NoticeKind.BOOKING_CONFIRMED, f"booking-confirmed:{booking.pk}",
        booking.venue_snapshot["name"], f"/bookings/{booking.pk}",
    )
    return booking


@transaction.atomic
def reserve(player_id, data, key):
    lookup = {"actor_id": player_id, "operation": "private_booking", "key": request_key(key)}
    digest = fingerprint(data)
    booker_lock(player_id)
    if cached := replay(lookup, digest):
        return cached
    now = business_now()
    venue, slot, total, ends_at = reservable_slot(player_id, data, now)
    claim = SlotClaim(
        facility=venue,
        slot=slot,
        starts_at=slot.starts_at,
        ends_at=ends_at,
        kind=ClaimKind.PRIVATE,
    )
    save_interval(claim)
    booking = confirm_booking(claim, player_id, total, venue, is_demo=settings.DEMO_BOOKING)
    return remember(lookup, digest, booking_data(booking, now), 201)


def release_booking(booking, claim, now):
    """Cancel a locked, confirmed booking and free its time. The record stays as history."""
    from apps.matches import notices
    from apps.matches.models import PlayerGame
    from apps.payments.models import DemoCheckout, DemoState, Payment, PaymentState
    from apps.splits.services import close_for_cancellation

    claim.released_at = now
    claim.save(update_fields=["released_at"])
    booking.status = BookingStatus.CANCELLED
    booking.cancelled_at = now
    booking.save(update_fields=["status", "cancelled_at"])
    Payment.objects.filter(booking=booking, state=PaymentState.PAID).update(
        state=PaymentState.REFUND_PENDING, checked_at=None,
    )
    DemoCheckout.objects.filter(booking=booking, state=DemoState.PAID).update(state=DemoState.REFUNDED)
    close_for_cancellation(booking, now)
    # A player match on this reservation ends with it. A match cancelled itself has already said so.
    game = PlayerGame.objects.filter(booking=booking, cancelled_at__isnull=True).first()
    if game:
        notices.cancelled(game)
    notify(
        [booking.player_id],
        NoticeKind.BOOKING_CANCELLED,
        f"booking-cancelled:{booking.pk}",
        booking.venue_snapshot["name"],
        f"/bookings/{booking.pk}",
    )


@transaction.atomic
def cancel(player_id, booking_id, key):
    lookup = {"actor_id": player_id, "operation": "cancel_private_booking", "key": request_key(key)}
    digest = fingerprint({"booking_id": booking_id})
    record_lock(player_id)
    ref = get_object_or_404(Booking.objects.select_related("claim"), pk=booking_id, player_id=player_id)
    if cached := replay(lookup, digest):
        return cached
    venue_lock(ref.claim.facility_id)
    booking = get_object_or_404(Booking.objects.select_for_update(), pk=booking_id, player_id=player_id)
    claim = SlotClaim.objects.select_for_update().get(pk=booking.claim_id)
    booking.claim = claim
    now = business_now()
    if booking.status == BookingStatus.CONFIRMED:
        if now > claim.starts_at - CANCELLATION_WINDOW:
            raise DomainError(409, "CANCELLATION_TOO_LATE", "The two-hour cancellation deadline has passed.")
        release_booking(booking, claim, now)
    return remember(lookup, digest, booking_data(booking, now), 200)
