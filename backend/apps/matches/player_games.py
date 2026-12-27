from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.capabilities import can_play, playing_q, require_play
from apps.accounts.models import Role
from apps.accounts.serializers import StrictSerializer
from apps.accounts.views import AccountView
from apps.bookings.models import Booking, BookingStatus
from apps.bookings.services import (
    booker_lock,
    can_book,
    participant_lock,
    release_booking,
    reserve,
    venue_lock,
)
from apps.community.friends import invitation, require_friend
from apps.community.serializers import InviteInput as InviteFriendInput
from apps.facilities.idempotency import fingerprint, remember, replay, request_key
from apps.facilities.management_api import parsed
from apps.facilities.models import Facility, Slot, SlotClaim
from apps.facilities.schedule import day_bounds, iso_utc
from apps.facilities.serializers import CatalogDate
from apps.operations.models import NoticeKind
from apps.payments import demo
from apps.payments.providers import provider
from config.errors import DomainError

from . import notices, places
from .models import GameFormat, GamePayment, PlayerGame, PlayerSeat, SeatStatus
from .notices import ACTIVE_SEATS
from .roster import roster

BOOKING_FIELDS = {"booking_id", "slot_id", "duration_minutes", "expected_total_price_kzt"}

class GameFields(StrictSerializer):
    title = serializers.CharField(max_length=100)
    capacity = serializers.IntegerField(min_value=2, max_value=30)
    game_format = serializers.ChoiceField(choices=GameFormat, default=GameFormat.FIVE)
    field_type = serializers.ChoiceField(choices=("INDOOR", "OUTDOOR"), allow_blank=True, default="")
    surface = serializers.ChoiceField(
        choices=("ARTIFICIAL_GRASS", "NATURAL_GRASS", "HARD_COURT"), allow_blank=True, default=""
    )
    skill = serializers.ChoiceField(
        choices=("ANY", "BEGINNER", "INTERMEDIATE", "ADVANCED"), allow_blank=True, default=""
    )
    competitive = serializers.BooleanField(default=False)
    invite_only = serializers.BooleanField(default=False)
    require_approval = serializers.BooleanField(default=False)
    reserve_capacity = serializers.IntegerField(min_value=0, max_value=30, default=0)
    payment_method = serializers.ChoiceField(
        choices=GamePayment.choices, default=GamePayment.CASH
    )
    automatic_split = serializers.BooleanField(default=False)
    player_price_kzt = serializers.IntegerField(min_value=0, max_value=2**31 - 1, default=0)
    signup_deadline = serializers.DateTimeField(required=False, allow_null=True)
    cancellation_deadline = serializers.DateTimeField(required=False, allow_null=True)
    comment = serializers.CharField(max_length=1500, allow_blank=True, default="")


class GameInput(GameFields):
    booking_id = serializers.UUIDField(required=False)
    slot_id = serializers.UUIDField(required=False)
    duration_minutes = serializers.ChoiceField(choices=(60, 90, 120), required=False)
    expected_total_price_kzt = serializers.IntegerField(min_value=0, required=False)

    def validate(self, attrs):
        if ("booking_id" in attrs) == ("slot_id" in attrs):
            raise serializers.ValidationError("Choose a published slot or your existing reservation.")
        if "slot_id" in attrs and not {"duration_minutes", "expected_total_price_kzt"} <= set(attrs):
            raise serializers.ValidationError("Review the duration and price of the published slot.")
        return attrs


class JoinInput(StrictSerializer):
    # Sent only for matches paid online: the confirmed amount and the simulated outcome.
    amount_kzt = serializers.IntegerField(min_value=0, required=False)
    outcome = serializers.ChoiceField(choices=("success", "failure"), required=False)
    # A chosen place on the pitch. Without one the first free place is taken.
    place = serializers.IntegerField(min_value=1, max_value=30, required=False)


class PlaceInput(StrictSerializer):
    place = serializers.IntegerField(min_value=1, max_value=30)


class SeatInput(StrictSerializer):
    seat_id = serializers.IntegerField(min_value=1)


def game_rows():
    return PlayerGame.objects.select_related("booking__claim__facility").annotate(
        seat_count=Count("seats", filter=Q(seats__status=SeatStatus.CONFIRMED)),
        reserve_count=Count("seats", filter=Q(seats__status=SeatStatus.RESERVE)),
    ).order_by("booking__claim__starts_at", "pk")


def eligible_bookings():
    return Booking.objects.filter(
        status=BookingStatus.CONFIRMED, player__is_active=True, claim__starts_at__gt=timezone.now(),
        claim__facility__in=Facility.objects.public().filter(is_sample=False),
    )


def public_games():
    return game_rows().filter(booking__in=eligible_bookings(), cancelled_at__isnull=True, invite_only=False)


def booking_live(row, now):
    return row.booking.status == BookingStatus.CONFIRMED and row.booking.claim.starts_at > now


def joining_open(row, now):
    return (
        booking_live(row, now) and not (row.closed_at or row.cancelled_at)
        and (row.signup_deadline is None or now < row.signup_deadline)
    )


def leave_cutoff(row):
    return row.cancellation_deadline or row.booking.claim.starts_at


def game_state(row, now, available):
    if row.cancelled_at or row.booking.status != BookingStatus.CONFIRMED:
        return "CANCELLED"
    if row.booking.claim.ends_at <= now:
        return "FINISHED"
    if not booking_live(row, now):
        return "IN_PROGRESS"
    if not joining_open(row, now):
        return "CLOSED"
    return "OPEN" if available else "FULL"


def hosting(row):
    """Places taken by the host: one, or none for an owner who does not play."""
    return int(row.host_plays)


def own_venue(row):
    """The venue's owner is the host. Nobody can otherwise hold a reservation on their own field."""
    return row.booking.player_id == row.booking.claim.facility.owner_id


def next_seat_status(row, confirmed, reserves):
    if confirmed + hosting(row) < row.capacity:
        return SeatStatus.CONFIRMED
    if reserves < row.reserve_capacity:
        return SeatStatus.RESERVE
    return None


def mock_payments():
    return settings.DEMO_BOOKING or settings.MOCK_PAYMENTS


def seat_price(row):
    return row.booking.total_price_kzt // row.capacity if row.automatic_split else row.player_price_kzt


def seat_payment(row, seat, now):
    """PAID, REFUNDED, or None when nothing was paid for this place."""
    if seat is None or seat.paid_at is None:
        return None
    refunded = (
        seat.status not in ACTIVE_SEATS or row.cancelled_at is not None
        or row.booking.status != BookingStatus.CONFIRMED
        # A request or reserve place that never got in by kickoff is returned.
        or (seat.status != SeatStatus.CONFIRMED and not booking_live(row, now))
    )
    return "REFUNDED" if refunded else "PAID"


def lineup(row, user, viewer):
    """Confirmed players in the order of their places on the pitch."""
    at = places.layout(row)
    ids = sorted(at, key=at.get)
    named = {row.booking.player_id} if row.host_plays and user and user.is_authenticated else ()
    return [
        {**entry, "place": at[player], "host": row.host_plays and player == row.booking.player_id}
        for player, entry in zip(ids, roster(ids, viewer or user, named=named), strict=True)
    ]


def data(row, user=None, viewer=None):
    claim = row.booking.claim
    now = timezone.now()
    available = max(row.capacity - row.seat_count - hosting(row), 0)
    total = row.booking.total_price_kzt
    amount = seat_price(row)
    accepting = joining_open(row, now)
    next_seat = next_seat_status(row, row.seat_count, row.reserve_count)
    join_action = None
    if accepting and next_seat == SeatStatus.CONFIRMED:
        join_action = "REQUEST" if row.require_approval else "JOIN"
    elif accepting and next_seat == SeatStatus.RESERVE:
        join_action = "REQUEST_RESERVE" if row.require_approval else "RESERVE"
    result = {
        "id": str(row.pk), "title": row.title, "capacity": row.capacity,
        "player_count": row.seat_count + hosting(row), "host_plays": row.host_plays, "own_venue": own_venue(row), "free_count": available,
        # Signed-in players see who is organising. The public list and guests see only published profiles.
        "players": lineup(row, user, viewer),
        "starts_at": iso_utc(claim.starts_at), "ends_at": iso_utc(claim.ends_at),
        "duration_minutes": int((claim.ends_at - claim.starts_at).total_seconds() // 60),
        "facility_name": row.booking.venue_snapshot["name"], "facility_id": str(claim.facility_id),
        "open": accepting, "state": game_state(row, now, available), "join_action": join_action,
        "game_format": row.game_format, "field_type": row.field_type, "surface": row.surface, "skill": row.skill,
        "competitive": row.competitive, "invite_only": row.invite_only, "require_approval": row.require_approval,
        "reserve_capacity": row.reserve_capacity, "reserve_count": row.reserve_count,
        "payment_method": row.payment_method, "automatic_split": row.automatic_split,
        "field_cost_kzt": total, "player_price_kzt": amount,
        "host_share_kzt": total - amount * (row.capacity - hosting(row)) if row.automatic_split else None,
        "signup_deadline": iso_utc(row.signup_deadline) if row.signup_deadline else None,
        "cancellation_deadline": iso_utc(row.cancellation_deadline) if row.cancellation_deadline else None,
        "comment": row.comment,
    }
    if user is not None and user.is_authenticated:
        host = row.booking.player_id == user.pk
        result["host"] = host
        seat = row.seats.filter(player=user).first()
        status = seat.status if seat else None
        if host or not can_book(user) or status in ACTIVE_SEATS or status == SeatStatus.REMOVED:
            result["join_action"] = None
        result["seat_status"] = status
        result["seat_payment"] = seat_payment(row, seat, now)
        result["seat_paid_kzt"] = seat.paid_kzt if seat and seat.paid_at else None
        result["joined"] = status == SeatStatus.CONFIRMED
        playing = result["joined"] or (host and row.host_plays)
        live = booking_live(row, now) and row.cancelled_at is None
        result["can_move"] = playing and live
        # A closed match spreads only through its host.
        result["can_invite"] = accepting and bool(next_seat) and (host or (playing and not row.invite_only))
        result["can_leave"] = (
            status in ACTIVE_SEATS and booking_live(row, now) and row.cancelled_at is None
            and now < leave_cutoff(row)
        )
        if host:
            result["can_manage"] = booking_live(row, now) and row.cancelled_at is None
            result["can_reopen"] = (
                result["can_manage"] and can_play(user) and not accepting
                and (row.signup_deadline is None or now < row.signup_deadline)
            )
            result["booking_id"] = str(row.booking_id)
            result["invite_code"] = str(row.invite_code) if row.invite_only else None
            result["roster"] = [
                {"id": seat.pk, "display_name": seat.player.display_name, "status": seat.status,
                 "paid": seat.paid_at is not None,
                 "can_approve": accepting and next_seat is not None and seat.status == SeatStatus.PENDING
                 and can_play(user) and can_play(seat.player)}
                for seat in row.seats.filter(status__in=ACTIVE_SEATS).select_related("player")
                .order_by("created_at", "pk")
            ]
    return result


def has_invite(row, candidate):
    try:
        return bool(candidate and UUID(candidate) == row.invite_code)
    except (TypeError, ValueError, AttributeError):
        return False


def can_view(row, user, invite):
    if user.is_authenticated and (
        row.booking.player_id == user.pk or row.seats.filter(player=user).exists()
    ):
        return True
    return (
        not row.cancelled_at and eligible_bookings().filter(pk=row.booking_id).exists()
        and (not row.invite_only or has_invite(row, invite))
    )


def validate_fields(form, booking, now):
    for field in ("signup_deadline", "cancellation_deadline"):
        value = form.get(field)
        if value is not None and not now < value <= booking.claim.starts_at:
            raise DomainError(400, "VALIDATION_ERROR", "Deadlines must be before kickoff and after the current time.",
                              fields={field: ["Choose a future time before kickoff."]})
    if form.get("payment_method") == GamePayment.ONLINE and not mock_payments():
        raise DomainError(503, "PAYMENT_DISABLED", "Online payment is not available.")
    if form.get("player_price_kzt", 0) > booking.total_price_kzt:
        raise DomainError(400, "VALIDATION_ERROR", "The player price cannot exceed the venue price.")


class GameQuery(serializers.Serializer):
    facility_id = serializers.UUIDField(required=False)
    date = CatalogDate(required=False)
    game_format = serializers.ChoiceField(choices=GameFormat.choices, required=False)


class GameList(AccountView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        filters = parsed(GameQuery, request.query_params.dict())
        query = public_games()
        if facility := filters.get("facility_id"):
            query = query.filter(booking__claim__facility_id=facility)
        if day := filters.get("date"):
            start, end = day_bounds(day)
            query = query.filter(booking__claim__starts_at__gte=start, booking__claim__starts_at__lt=end)
        if game_format := filters.get("game_format"):
            query = query.filter(game_format=game_format)
        # Matches that have already kicked off are not eligible, so this is the upcoming list.
        return Response([data(row) for row in query[:100]])


class GameDetail(AccountView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        row = get_object_or_404(game_rows(), pk=pk)
        if not can_view(row, request.user, request.query_params.get("invite")):
            raise DomainError(404, "NOT_FOUND", "This player match is unavailable.")
        return Response(data(row, request.user))

    @transaction.atomic
    def patch(self, request, pk):
        if not request.user.is_authenticated:
            raise DomainError(401, "UNAUTHENTICATED", "Sign in to manage your match.")
        require_play(participant_lock(request.user.pk))
        row = get_object_or_404(PlayerGame.objects.select_for_update(of=("self",)), pk=pk, booking__player=request.user)
        row.booking = Booking.objects.select_for_update().get(pk=row.booking_id)
        now = timezone.now()
        if not booking_live(row, now) or row.cancelled_at:
            raise DomainError(409, "GAME_CLOSED", "This player match is closed.")
        form = GameFields(data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        fields = form.validated_data
        if own_venue(row):
            # Players of an owner's match pay nothing or an equal share of the field, whatever the form holds.
            capacity = fields.get("capacity", row.capacity)
            priced = fields.get("player_price_kzt", row.player_price_kzt)
            fields["player_price_kzt"] = row.booking.total_price_kzt // capacity if priced else 0
        validate_fields({field: value for field, value in fields.items() if value != getattr(row, field)},
                        row.booking, now)
        confirmed = row.seats.filter(status=SeatStatus.CONFIRMED).count()
        if fields.get("capacity", row.capacity) < confirmed + hosting(row):
            raise DomainError(409, "CAPACITY_FULL", "Capacity cannot be smaller than the confirmed roster.")
        # A requested or reserve place was taken at the advertised price too, and may already be paid.
        taken = row.seats.filter(status__in=ACTIVE_SEATS).exists()
        if taken and any(
            field in fields and fields[field] != getattr(row, field)
            for field in ("payment_method", "player_price_kzt", "automatic_split")
        ):
            raise DomainError(409, "PRICE_CHANGED", "Pricing cannot change after a player has confirmed.")
        if taken and row.automatic_split and fields.get("capacity", row.capacity) != row.capacity:
            raise DomainError(409, "PRICE_CHANGED", "Capacity cannot change an agreed automatic split.")
        if fields.get("reserve_capacity", row.reserve_capacity) < row.seats.filter(status=SeatStatus.RESERVE).count():
            raise DomainError(409, "CAPACITY_FULL", "Reserve capacity cannot be smaller than the reserve list.")
        if own_venue(row) and fields.get("automatic_split"):
            raise DomainError(400, "VALIDATION_ERROR", "An owner's match has no field cost to split.")
        for field, value in fields.items():
            setattr(row, field, value)
        if fields:
            row.save(update_fields=list(fields))
            promote_reserves(row, now)
            places.settle(row)
        return Response(data(game_rows().get(pk=pk), request.user))


class HostedGames(AccountView):
    """A venue owner plays like anyone else, so this is open to every account that can hold a match."""

    def get(self, request):
        if request.user.role == Role.ADMIN:
            raise DomainError(403, "FORBIDDEN", "A player account is required to manage reservations.")
        return Response({
            "mock_payments": mock_payments(),
            "demo_booking": settings.DEMO_BOOKING,
            # Latest first, so upcoming matches are never pushed out of the page by old ones.
            "games": [data(row, viewer=request.user) for row in game_rows().filter(booking__player=request.user)
                      .order_by("-booking__claim__starts_at", "pk")[:100]],
            # A paid place stays listed after leaving, so the refund can still be seen.
            "participations": [data(row, request.user) for row in game_rows().filter(
                pk__in=PlayerSeat.objects.filter(
                    Q(status__in=ACTIVE_SEATS) | Q(paid_at__isnull=False), player=request.user,
                ).values("game_id"),
            ).order_by("-booking__claim__starts_at", "pk")[:100]],
            "bookings": [
                {"id": str(row.pk), "facility_name": row.venue_snapshot["name"],
                 "starts_at": iso_utc(row.claim.starts_at), "ends_at": iso_utc(row.claim.ends_at),
                 "total_price_kzt": row.total_price_kzt}
                for row in eligible_bookings().filter(
                    player=request.user, player_game__isnull=True, claim__facility__sports__slug="football",
                ).select_related("claim").order_by("claim__starts_at", "pk")[:100]
            ],
        })

    @transaction.atomic
    def post(self, request):
        form = parsed(GameInput, request.data)
        booker_lock(request.user.pk)
        digest = fingerprint(form)
        ref = form.get("booking_id")
        lookup = None
        if not ref:
            key = request_key(request.headers.get("Idempotency-Key", ""))
            lookup = {"actor_id": request.user.pk, "operation": "host_player_game", "key": key}
            if old := replay(lookup, digest):
                return Response(old[0], status=old[1])
            slot = get_object_or_404(Slot.objects.select_related("facility"), pk=form["slot_id"],
                                         facility__in=Facility.objects.public().filter(is_sample=False),
                                         facility__sports__slug="football")
            duration = (slot.ends_at - slot.starts_at).total_seconds() / 60
            if duration != form["duration_minutes"]:
                raise DomainError(409, "SLOT_CHANGED", "The published slot no longer matches the requested duration.")
            source = {"slot_id": slot.pk, "expected_total_price_kzt": form["expected_total_price_kzt"]}
            ref = book_field(request.user.pk, source, f"game:{fingerprint(key)}")
        booking = get_object_or_404(
            eligible_bookings().select_for_update(of=("self",), no_key=True), pk=ref, player=request.user,
            claim__facility__sports__slug="football",
        )
        if lookup and (booking.claim.ends_at - booking.claim.starts_at).total_seconds() / 60 != form["duration_minutes"]:
            raise DomainError(409, "SLOT_CHANGED", "The published slot no longer matches the requested duration.")
        fields = {field: value for field, value in form.items() if field not in BOOKING_FIELDS}
        validate_fields(fields, booking, timezone.now())
        game, created = PlayerGame.objects.get_or_create(booking=booking, defaults=fields)
        if not created and any(getattr(game, field) != value for field, value in fields.items()):
            raise DomainError(409, "GAME_ALREADY_EXISTS", "This reservation already has a player match.")
        result = data(game_rows().get(pk=game.pk), request.user)
        status = 201 if created else 200
        if lookup:
            remember(lookup, digest, result, status)
        return Response(result, status=status)


def book_field(player_id, source, key):
    """Reserve the field for a new match, paying with a mock payment where demo booking is on."""
    if not settings.DEMO_BOOKING:
        reservation, _ = reserve(player_id, source, key)
        return reservation["id"]
    # One transaction with the match: if publishing fails, nothing stays booked or paid.
    checkout, _ = demo.start(player_id, source, key)
    return demo.pay(player_id, checkout["id"], provider().methods[0], False, key)["booking_id"]


def promote_reserves(row, now):
    # Reserves signed up in time, so they still move up after registration closes.
    if not booking_live(row, now) or row.cancelled_at:
        return
    free = row.capacity - hosting(row) - row.seats.filter(status=SeatStatus.CONFIRMED).count()
    if free > 0:
        next_ids = list(row.seats.filter(playing_q("player__"), status=SeatStatus.RESERVE).order_by("created_at", "pk")
                        .values_list("pk", flat=True)[:free])
        promoted = row.seats.filter(pk__in=next_ids)
        players = list(promoted.values_list("player_id", flat=True))
        promoted.update(status=SeatStatus.CONFIRMED, place=None)
        places.settle(row)
        notices.tell(row, players, NoticeKind.PLAYER_GAME_CONFIRMED)


def cancel_game(row, now, tell=True):
    """Cancel a locked match. An owner's match also frees the field, so its venue must be locked first."""
    row.cancelled_at = now
    row.save(update_fields=["cancelled_at"])
    if tell:
        notices.cancelled(row)
    if own_venue(row):
        claim = SlotClaim.objects.select_for_update().get(pk=row.booking.claim_id)
        row.booking.claim = claim
        release_booking(row.booking, claim, now)


class GameAction(AccountView):
    @transaction.atomic
    def post(self, request, pk, action):
        player = participant_lock(request.user.pk)
        if action == "cancel":
            # Cancelling an owner's match frees the field, which is locked before the match like any schedule change.
            facility = PlayerGame.objects.filter(pk=pk, booking__player=player).values_list(
                "booking__claim__facility_id", "booking__claim__facility__owner_id"
            ).first()
            if facility and facility[1] == player.pk:
                venue_lock(facility[0])
        row = get_object_or_404(PlayerGame.objects.select_for_update(), pk=pk)
        row.booking = Booking.objects.select_for_update().get(pk=row.booking_id)
        host = row.booking.player_id == player.pk
        now = timezone.now()
        if action != "join" and not host and not can_view(row, player, None):
            raise DomainError(404, "NOT_FOUND", "This player match is unavailable.")
        if action == "cancel" and host:
            if row.cancelled_at is None and booking_live(row, now):
                cancel_game(row, now)
        elif action in {"close", "reopen", "approve", "remove", "decline"} and host:
            self.manage(request, row, action, now)
        elif action == "leave" and not host:
            if now >= leave_cutoff(row) and row.seats.filter(player=player, status__in=ACTIVE_SEATS).exists():
                raise DomainError(409, "CANCELLATION_TOO_LATE", "The participation cancellation deadline has passed.")
            if row.seats.filter(player=player, status__in=ACTIVE_SEATS).update(status=SeatStatus.LEFT):
                notices.tell(row, [row.booking.player_id], NoticeKind.PLAYER_GAME_LEFT, player.display_name)
            promote_reserves(row, now)
        elif action == "place":
            seated = row.host_plays if host else row.seats.filter(player=player, status=SeatStatus.CONFIRMED).exists()
            if not seated or not booking_live(row, now) or row.cancelled_at:
                raise DomainError(409, "GAME_CLOSED", "Only players of an upcoming match can change places.")
            places.take(row, player.pk, parsed(PlaceInput, request.data)["place"])
        elif action == "invite":
            self.invite(row, player, host, parsed(InviteFriendInput, request.data)["player_id"], now)
        elif action == "join" and not host:
            if not can_book(player):
                raise DomainError(403, "FORBIDDEN", "A player account is required to join this match.")
            if row.invite_only and not has_invite(row, request.query_params.get("invite")):
                raise DomainError(404, "NOT_FOUND", "This player match is unavailable.")
            if not joining_open(row, now) or not eligible_bookings().filter(pk=row.booking_id).exists():
                raise DomainError(409, "GAME_CLOSED", "This player match is closed.")
            self.join(row, player, parsed(JoinInput, request.data), now)
        else:
            raise DomainError(403, "FORBIDDEN", "This player match action is unavailable.")
        return Response(data(game_rows().get(pk=pk), player))

    def join(self, row, player, form, now):
        seat = row.seats.filter(player=player).first()
        if seat and seat.status in ACTIVE_SEATS:
            return
        if seat and seat.status == SeatStatus.REMOVED:
            raise DomainError(403, "FORBIDDEN", "The host has removed your participation.")
        next_status = self.next_status(row)
        status = SeatStatus.PENDING if row.require_approval else next_status
        # Places are written down before the newcomer arrives, so that nobody already playing moves.
        places.settle(row)
        if "place" in form and status != SeatStatus.CONFIRMED:
            raise DomainError(409, "PLACE_UNAVAILABLE", "A place can no longer be chosen. Review the match first.")
        paid = self.charge(row, form, now)
        if seat:
            seat.status = status
            seat.created_at = now
            seat.paid_at, seat.paid_kzt = paid
            seat.place = None
            seat.save(update_fields=["status", "created_at", "paid_at", "paid_kzt", "place"])
        else:
            PlayerSeat.objects.create(game=row, player=player, status=status, paid_at=paid[0], paid_kzt=paid[1])
        if status == SeatStatus.CONFIRMED:
            if "place" in form:
                places.take(row, player.pk, form["place"])
            else:
                places.settle(row)
        kind = NoticeKind.PLAYER_GAME_REQUEST if status == SeatStatus.PENDING else NoticeKind.PLAYER_GAME_JOINED
        notices.tell(row, [row.booking.player_id], kind, player.display_name)

    def charge(self, row, form, now):
        price = seat_price(row)
        if row.payment_method != GamePayment.ONLINE or not price:
            return None, 0
        if not mock_payments():
            raise DomainError(503, "PAYMENT_DISABLED", "Online payment is not available.")
        if "outcome" not in form:
            raise DomainError(402, "PAYMENT_REQUIRED", "Pay for your place to join this match.")
        if form.get("amount_kzt") != price:
            raise DomainError(409, "PRICE_CHANGED", "The price changed. Review it before paying.")
        if form["outcome"] == "failure":
            raise DomainError(409, "PAYMENT_FAILED", "The mock payment failed. You were not added to the match.")
        return now, price

    def invite(self, row, player, host, friend_id, now):
        require_play(player)
        playing = row.host_plays if host else row.seats.filter(player=player, status=SeatStatus.CONFIRMED).exists()
        if not (host or (playing and not row.invite_only)):
            raise DomainError(403, "FORBIDDEN", "You cannot invite players to this match.")
        if not joining_open(row, now) or not eligible_bookings().filter(pk=row.booking_id).exists():
            raise DomainError(409, "GAME_CLOSED", "This player match is closed.")
        self.next_status(row)
        friend = require_friend(player.pk, friend_id)
        if friend.pk == row.booking.player_id or row.seats.filter(
            player=friend, status__in=(*ACTIVE_SEATS, SeatStatus.REMOVED)
        ).exists():
            raise DomainError(409, "CANNOT_INVITE", "This player cannot be invited to this match.")
        link = f"/player-games/{row.pk}" + (f"?invite={row.invite_code}" if row.invite_only else "")
        invitation(friend.pk, player.pk, row.pk, row.title, link)

    def next_status(self, row):
        status = next_seat_status(
            row, row.seats.filter(status=SeatStatus.CONFIRMED).count(),
            row.seats.filter(status=SeatStatus.RESERVE).count(),
        )
        if status is not None:
            return status
        raise DomainError(409, "CAPACITY_FULL", "This player match is full.")

    def manage(self, request, row, action, now):
        if not booking_live(row, now) or row.cancelled_at:
            raise DomainError(409, "GAME_CLOSED", "This player match is closed.")
        if action in {"reopen", "approve"}:
            require_play(request.user)
        if action in {"close", "reopen"}:
            if action == "reopen" and row.signup_deadline and now >= row.signup_deadline:
                raise DomainError(409, "GAME_CLOSED", "Edit the signup deadline before reopening registration.")
            row.closed_at = now if action == "close" else None
            row.save(update_fields=["closed_at"])
        else:
            seat = get_object_or_404(row.seats, pk=parsed(SeatInput, request.data)["seat_id"])
            places.settle(row)
            if action == "approve" and seat.status == SeatStatus.PENDING:
                if not joining_open(row, now):
                    raise DomainError(409, "GAME_CLOSED", "This player match is closed.")
                if not can_play(seat.player):
                    raise DomainError(409, "PLAYER_UNAVAILABLE", "This player can no longer join matches.")
                seat.status = self.next_status(row)
                seat.place = None
                kind = (NoticeKind.PLAYER_GAME_CONFIRMED if seat.status == SeatStatus.CONFIRMED
                        else NoticeKind.PLAYER_GAME_RESERVED)
                notices.tell(row, [seat.player_id], kind)
            elif (action == "remove" and seat.status in ACTIVE_SEATS) or (
                action == "decline" and seat.status == SeatStatus.PENDING
            ):
                notices.tell(row, [seat.player_id], NoticeKind.PLAYER_GAME_DECLINED)
                seat.status = SeatStatus.REMOVED
            else:
                return
            seat.save(update_fields=["status", "place"])
        promote_reserves(row, now)
        places.settle(row)
