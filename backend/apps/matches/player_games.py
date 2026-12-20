from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.serializers import StrictSerializer
from apps.accounts.views import AccountView
from apps.bookings.models import Booking, BookingStatus
from apps.bookings.services import player_lock
from apps.bookings.views import PlayerView
from apps.facilities.management_api import parsed
from apps.facilities.models import Facility
from apps.facilities.schedule import iso_utc
from config.errors import DomainError

from .models import PlayerGame, PlayerSeat


class GameInput(StrictSerializer):
    booking_id = serializers.UUIDField()
    title = serializers.CharField(max_length=100)
    capacity = serializers.IntegerField(min_value=2, max_value=30)


def game_rows():
    return PlayerGame.objects.select_related("booking__claim__facility").annotate(
        seat_count=Count("seats")
    ).order_by("booking__claim__starts_at", "pk")


def eligible_bookings():
    return Booking.objects.filter(
        status=BookingStatus.CONFIRMED, player__is_active=True, claim__starts_at__gt=timezone.now(),
        claim__facility__in=Facility.objects.public().filter(is_sample=False),
    )


def public_games():
    return game_rows().filter(booking__in=eligible_bookings(), cancelled_at__isnull=True)


def data(row):
    return {
        "id": str(row.pk),
        "title": row.title,
        "capacity": row.capacity,
        "player_count": row.seat_count + 1,
        "starts_at": iso_utc(row.booking.claim.starts_at),
        "facility_name": row.booking.venue_snapshot["name"],
        "facility_id": str(row.booking.claim.facility_id),
        "open": row.cancelled_at is None and row.booking.status == BookingStatus.CONFIRMED
        and row.booking.claim.starts_at > timezone.now(),
    }


class GameList(AccountView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response([data(row) for row in public_games()[:100]])


class GameDetail(AccountView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        row = public_games().filter(pk=pk).first()
        visible = row is not None
        user = request.user
        if row is None and user.is_authenticated:
            joined_ids = PlayerSeat.objects.filter(player=user).values("game_id")
            row = game_rows().filter(Q(booking__player=user) | Q(pk__in=joined_ids), pk=pk).first()
        if row is None:
            raise DomainError(404, "NOT_FOUND", "This player match is unavailable.")
        result = data(row)
        result["open"] = visible
        if user.is_authenticated:
            result["host"] = row.booking.player_id == user.pk
            result["joined"] = row.seats.filter(player=user).exists()
        return Response(result)


class HostedGames(PlayerView):
    def get(self, request):
        return Response({
            "games": [data(row) for row in game_rows().filter(booking__player=request.user)[:100]],
            "bookings": [
                {
                    "id": str(row.pk), "facility_name": row.venue_snapshot["name"],
                    "starts_at": iso_utc(row.claim.starts_at),
                }
                for row in eligible_bookings().filter(
                    player=request.user, player_game__isnull=True
                ).select_related("claim").order_by("claim__starts_at", "pk")[:100]
            ],
        })

    @transaction.atomic
    def post(self, request):
        form = parsed(GameInput, request.data)
        player_lock(request.user.pk)
        booking = get_object_or_404(
            eligible_bookings().select_for_update(), pk=form["booking_id"], player=request.user,
        )
        game, created = PlayerGame.objects.get_or_create(
            booking=booking, defaults={"title": form["title"], "capacity": form["capacity"]},
        )
        if not created and (game.title, game.capacity) != (form["title"], form["capacity"]):
            raise DomainError(409, "GAME_ALREADY_EXISTS", "This reservation already has a player match.")
        return Response(data(game_rows().get(pk=game.pk)), status=201 if created else 200)


class GameAction(PlayerView):
    @transaction.atomic
    def post(self, request, pk, action):
        player = request.user
        player_lock(player.pk)
        row = get_object_or_404(PlayerGame.objects.select_for_update(), pk=pk)
        booking = Booking.objects.select_for_update().get(pk=row.booking_id)
        row.booking = booking
        host = booking.player_id == player.pk
        if action == "cancel" and host:
            if row.cancelled_at is None:
                row.cancelled_at = timezone.now()
                row.save(update_fields=["cancelled_at"])
        elif action == "leave" and not host:
            row.seats.filter(player=player).delete()
        elif action == "join" and not host:
            if row.cancelled_at or not eligible_bookings().filter(pk=booking.pk).exists():
                raise DomainError(409, "GAME_CLOSED", "This player match is closed.")
            if not row.seats.filter(player=player).exists():
                if row.seats.count() + 1 >= row.capacity:
                    raise DomainError(409, "CAPACITY_FULL", "This player match is full.")
                PlayerSeat.objects.create(game=row, player=player)
        else:
            raise DomainError(403, "FORBIDDEN", "This player match action is unavailable.")
        row.seat_count = row.seats.count()
        return Response(data(row))
