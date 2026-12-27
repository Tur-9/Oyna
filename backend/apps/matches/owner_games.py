"""A venue owner opens a match on their own field. The field is theirs, so nothing is charged for it."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts.serializers import StrictSerializer
from apps.bookings.models import Booking
from apps.bookings.services import reservable_slot, snapshot
from apps.facilities.idempotency import fingerprint, remember, replay, request_key
from apps.facilities.management_api import OwnerView, parsed
from apps.facilities.models import ClaimKind, Facility, Slot, SlotClaim
from apps.facilities.scheduling_service import approved_owner, owner_lock, save_interval
from config.errors import DomainError

from .models import GameFormat, GamePayment, PlayerGame
from .player_games import data, game_rows, mock_payments


class OwnerGameInput(StrictSerializer):
    slot_id = serializers.UUIDField()
    expected_total_price_kzt = serializers.IntegerField(min_value=0)
    title = serializers.CharField(max_length=100)
    capacity = serializers.IntegerField(min_value=2, max_value=30)
    game_format = serializers.ChoiceField(choices=GameFormat.choices, default=GameFormat.FIVE)
    # Players pay either nothing or an equal share of the usual price of the field.
    free = serializers.BooleanField(default=False)
    payment_method = serializers.ChoiceField(choices=GamePayment.choices, default=GamePayment.CASH)
    host_plays = serializers.BooleanField(default=True)
    invite_only = serializers.BooleanField(default=False)
    comment = serializers.CharField(max_length=1500, allow_blank=True, default="")


@transaction.atomic
def open_match(owner_id, facility_id, form, key):
    lookup = {"actor_id": owner_id, "operation": "open_owner_match", "key": request_key(key)}
    digest = fingerprint({"facility": str(facility_id), **form})
    approved_owner(owner_lock(owner_id))
    if old := replay(lookup, digest):
        return old
    venue = get_object_or_404(Facility.objects.only("pk"), pk=facility_id, owner_id=owner_id)
    if not Facility.objects.public().filter(pk=venue.pk, is_sample=False, sports__slug="football").exists():
        raise DomainError(409, "VENUE_UNAVAILABLE", "Matches can be opened only on a published football field.")
    get_object_or_404(Slot.objects.only("pk"), pk=form["slot_id"], facility_id=facility_id)
    if form["payment_method"] == GamePayment.ONLINE and not form["free"] and not mock_payments():
        raise DomainError(503, "PAYMENT_DISABLED", "Online payment is not available.")
    venue, slot, total, ends_at = reservable_slot(owner_id, form, timezone.now(), own=True)
    claim = SlotClaim(
        facility=venue, slot=slot, starts_at=slot.starts_at, ends_at=ends_at, kind=ClaimKind.PRIVATE
    )
    save_interval(claim)
    booking = Booking.objects.create(
        claim=claim, player_id=owner_id, total_price_kzt=total, venue_snapshot=snapshot(venue)
    )
    fields = {name: form[name] for name in ("title", "capacity", "game_format", "host_plays", "invite_only", "comment")}
    price = 0 if form["free"] else total // form["capacity"]
    game = PlayerGame.objects.create(
        booking=booking, player_price_kzt=price,
        payment_method=GamePayment.CASH if not price else form["payment_method"], **fields,
    )
    return remember(lookup, digest, data(game_rows().get(pk=game.pk), booking.player), 201)


class OwnerVenueMatches(OwnerView):
    def post(self, request, pk):
        body, status = open_match(
            request.user.pk, pk, parsed(OwnerGameInput, request.data), request.headers.get("Idempotency-Key", "")
        )
        return Response(body, status=status)
