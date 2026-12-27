"""A venue owner opens a match on their own field. The field is theirs, so nothing is charged for it."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts.private_access import password_field
from apps.accounts.serializers import StrictSerializer
from apps.bookings.models import Booking
from apps.bookings.services import reservable_slot, snapshot
from apps.facilities.idempotency import fingerprint, remember, replay, request_key
from apps.facilities.management_api import OwnerView, parsed
from apps.facilities.models import ClaimKind, Facility, Slot, SlotClaim
from apps.facilities.scheduling_service import approved_owner, owner_lock, save_interval
from config.errors import DomainError

from .models import GameFormat, PlayerGame
from .player_games import access_fields, data, game_rows


class OwnerGameInput(StrictSerializer):
    slot_id = serializers.UUIDField()
    slot_count = serializers.IntegerField(min_value=1, max_value=12, required=False)
    expected_total_price_kzt = serializers.IntegerField(min_value=0)
    title = serializers.CharField(max_length=100)
    capacity = serializers.IntegerField(min_value=2, max_value=30)
    game_format = serializers.ChoiceField(choices=GameFormat.choices, default=GameFormat.FIVE)
    host_plays = serializers.BooleanField(default=True)
    is_private = serializers.BooleanField(required=False)
    password = password_field(required=False, allow_blank=False)
    comment = serializers.CharField(max_length=1500, allow_blank=True, default="")


@transaction.atomic
def open_match(owner_id, facility_id, form, key):
    lookup = {"actor_id": owner_id, "operation": "open_owner_match", "key": request_key(key)}
    # The password stays out of the stored fingerprint, which must not help anyone guess it.
    shown = {name: value for name, value in form.items() if name != "password"}
    digest = fingerprint({"facility": str(facility_id), **shown})
    approved_owner(owner_lock(owner_id))
    if old := replay(lookup, digest):
        return old
    venue = get_object_or_404(Facility.objects.only("pk"), pk=facility_id, owner_id=owner_id)
    if not Facility.objects.public().filter(pk=venue.pk, is_sample=False, sports__slug="football").exists():
        raise DomainError(409, "VENUE_UNAVAILABLE", "Matches can be opened only on a published football field.")
    get_object_or_404(Slot.objects.only("pk"), pk=form["slot_id"], facility_id=facility_id)
    venue, slot, total, ends_at = reservable_slot(owner_id, form, timezone.now(), own=True)
    claim = SlotClaim(
        facility=venue, slot=slot, starts_at=slot.starts_at, ends_at=ends_at, kind=ClaimKind.PRIVATE
    )
    save_interval(claim)
    booking = Booking.objects.create(
        claim=claim, player_id=owner_id, total_price_kzt=total, venue_snapshot=snapshot(venue)
    )
    fields = {name: form[name] for name in ("title", "capacity", "game_format", "host_plays", "comment")}
    game = PlayerGame.objects.create(booking=booking, **fields, **access_fields(form))
    return remember(lookup, digest, data(game_rows().get(pk=game.pk), booking.player), 201)


class OwnerVenueMatches(OwnerView):
    def post(self, request, pk):
        body, status = open_match(
            request.user.pk, pk, parsed(OwnerGameInput, request.data), request.headers.get("Idempotency-Key", "")
        )
        return Response(body, status=status)
