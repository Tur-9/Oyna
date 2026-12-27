"""Demo checkout: hold a slot, simulate a payment, confirm or release."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.bookings.services import booker_lock, confirm_booking, record_lock, reservable_slot, venue_lock
from apps.facilities.idempotency import fingerprint, request_key
from apps.facilities.models import ClaimKind, SlotClaim
from apps.facilities.schedule import iso_utc
from apps.facilities.scheduling_service import save_interval
from config.errors import DomainError

from .models import AttemptStatus, DemoCheckout, DemoState, PaymentAttempt
from .providers import provider

MAX_OPEN_HOLDS = 3


def demo_required():
    if not settings.DEMO_BOOKING:
        raise DomainError(503, "PAYMENT_DISABLED", "Demo booking is not enabled.")


def checkout_data(checkout):
    claim = checkout.claim
    booking = checkout.booking
    state = checkout.state
    if state == DemoState.HELD and checkout.expires_at <= timezone.now():
        state = DemoState.EXPIRED
    venue = claim.facility
    return {
        "id": str(checkout.pk),
        "is_demo": True,
        "state": state,
        "amount_kzt": checkout.amount_kzt,
        "expires_at": iso_utc(checkout.expires_at),
        "server_time": iso_utc(timezone.now()),
        "booking_id": str(booking.pk) if booking else None,
        "facility_id": str(venue.pk),
        "facility_name": venue.name,
        "facility_address": venue.address,
        "starts_at": iso_utc(claim.starts_at),
        "ends_at": iso_utc(claim.ends_at),
        "methods": list(provider().methods),
        "attempts": [
            {
                "id": str(attempt.pk),
                "provider": attempt.provider,
                "method": attempt.method,
                "status": attempt.status,
                "reference": attempt.reference,
                "failure_reason": attempt.failure_reason,
                "created_at": iso_utc(attempt.created_at),
            }
            for attempt in checkout.attempts.all()
        ],
    }


def owned(player_id):
    return DemoCheckout.objects.filter(player_id=player_id).select_related("claim__facility", "booking")


@transaction.atomic
def start(player_id, form, key):
    demo_required()
    key = request_key(key)
    digest = fingerprint(form)
    booker_lock(player_id)
    if previous := owned(player_id).filter(key=key).first():
        if previous.fingerprint != digest:
            raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This request key was used with different data.")
        return checkout_data(previous), 200
    now = timezone.now()
    if owned(player_id).filter(state=DemoState.HELD, expires_at__gt=now).count() >= MAX_OPEN_HOLDS:
        raise DomainError(409, "TOO_MANY_HOLDS", "Finish or cancel your open checkouts first.")
    venue, slot, amount, ends_at = reservable_slot(player_id, form, now)
    claim = SlotClaim(
        facility=venue, slot=slot, kind=ClaimKind.PAYMENT_HOLD,
        starts_at=slot.starts_at, ends_at=ends_at,
    )
    save_interval(claim)
    checkout = DemoCheckout.objects.create(
        player_id=player_id, claim=claim, key=key, fingerprint=digest, amount_kzt=amount,
        expires_at=min(now + timedelta(minutes=settings.DEMO_HOLD_MINUTES), slot.starts_at),
    )
    return checkout_data(checkout), 201


def locked(player_id, checkout_id, lock=booker_lock):
    """Lock in the same order as every other booking write: actor, venue, then the record."""
    lock(player_id)
    reference = get_object_or_404(owned(player_id), pk=checkout_id)
    venue = venue_lock(reference.claim.facility_id)
    checkout = DemoCheckout.objects.select_for_update().get(pk=reference.pk)
    checkout.claim = SlotClaim.objects.select_for_update().get(pk=checkout.claim_id)
    checkout.claim.facility = venue
    return checkout


def release(checkout, state, now):
    checkout.state = state
    checkout.save(update_fields=["state"])
    checkout.claim.released_at = now
    checkout.claim.save(update_fields=["released_at"])


def settle(checkout, charge, now):
    """Apply a provider's final answer to a locked, held checkout."""
    if not charge.succeeded:
        release(checkout, DemoState.FAILED, now)
        return
    checkout.claim.kind = ClaimKind.PRIVATE
    checkout.claim.save(update_fields=["kind"])
    checkout.booking = confirm_booking(
        checkout.claim, checkout.player_id, checkout.amount_kzt, checkout.claim.facility, is_demo=True
    )
    checkout.state = DemoState.PAID
    checkout.save(update_fields=["state", "booking"])


@transaction.atomic
def pay(player_id, checkout_id, method, simulate_failure, key):
    demo_required()
    key = request_key(key)
    checkout = locked(player_id, checkout_id)
    if checkout.attempts.filter(key=key).exists():
        return checkout_data(checkout)
    now = timezone.now()
    if checkout.state == DemoState.HELD and checkout.expires_at <= now:
        # Returned, not raised: an exception would roll the release back.
        release(checkout, DemoState.EXPIRED, now)
        return checkout_data(checkout)
    if checkout.state != DemoState.HELD:
        raise DomainError(409, "PAYMENT_CLOSED", "This checkout is already closed.")
    gateway = provider()
    charge = gateway.charge(checkout.amount_kzt, method, simulate_failure=simulate_failure)
    PaymentAttempt.objects.create(
        checkout=checkout, provider=gateway.code, method=method, key=key,
        status=AttemptStatus.SUCCEEDED if charge.succeeded else AttemptStatus.FAILED,
        reference=charge.reference, failure_reason=charge.failure_reason, amount_kzt=checkout.amount_kzt,
    )
    settle(checkout, charge, now)
    return checkout_data(checkout)


@transaction.atomic
def abandon(player_id, checkout_id):
    checkout = locked(player_id, checkout_id, record_lock)
    if checkout.state == DemoState.HELD:
        release(checkout, DemoState.CANCELLED, timezone.now())
    return checkout_data(checkout)
