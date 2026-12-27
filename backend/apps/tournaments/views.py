from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.accounts.serializers import StrictSerializer
from apps.accounts.views import AccountView
from apps.bookings.services import player_lock
from apps.facilities.management_api import OwnerOnly, parsed
from apps.facilities.models import ClaimKind, Facility, Slot, SlotClaim
from apps.facilities.schedule import iso_utc, validate_interval
from apps.facilities.scheduling_service import (
    facility_lock,
    owner_and_venue_approved,
    owner_lock,
    save_interval,
    slot_conflict,
)
from config.errors import DomainError

from .models import Entry, Tournament, TournamentState


class TournamentInput(StrictSerializer):
    slot_id = serializers.UUIDField()
    sport = serializers.SlugField(max_length=50)
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(max_length=1500, allow_blank=True, default="")
    capacity = serializers.IntegerField(min_value=2, max_value=128)


def tournament_rows():
    return Tournament.objects.select_related("slot__facility", "sport", "organizer").annotate(entry_count=Count("entries"))


def public_rows():
    return tournament_rows().filter(
        state__in=[TournamentState.OPEN, TournamentState.CLOSED],
        slot__facility__in=Facility.objects.public(),
        organizer__is_active=True,
    )


def data(row):
    return {
        "id": str(row.pk),
        "name": row.name,
        "description": row.description,
        "capacity": row.capacity,
        "entry_count": row.entry_count,
        "state": row.state,
        "starts_at": iso_utc(row.starts_at),
        "ends_at": iso_utc(row.ends_at),
        "upcoming": row.starts_at > timezone.now(),
        "sport": row.sport.slug,
        "sport_name": row.sport.name,
        "facility_id": str(row.slot.facility_id),
        "facility_name": row.slot.facility.name,
        "organizer_verified": row.organizer.is_verified,
    }


def host_only(user, *, verified=False):
    if not user.is_authenticated or not (user.is_organizer or user.is_venue_owner):
        raise DomainError(403, "FORBIDDEN", "An organizer or venue owner account is required.")
    if verified and not user.is_verified:
        raise DomainError(403, "ORGANIZER_NOT_VERIFIED", "Complete organizer or owner verification first.")


def host_venues():
    # A venue needs an approved operator to confirm the time, so directory listings without one are left out.
    return Facility.objects.public().filter(is_sample=False)


class TournamentList(AccountView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response([data(row) for row in public_rows().filter(ends_at__gt=timezone.now())[:100]])


class TournamentDetail(AccountView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        row = public_rows().filter(pk=pk).first()
        user = request.user
        if row is None and user.is_authenticated:
            row = tournament_rows().filter(
                Q(organizer=user) | Q(slot__facility__owner=user), pk=pk
            ).first()
        if row is None:
            raise DomainError(404, "NOT_FOUND", "This tournament is unavailable.")
        result = data(row)
        if user.is_authenticated:
            result["joined"] = row.entries.filter(player=user).exists()
            result["can_manage"] = row.organizer_id == user.pk
            result["can_review"] = user.is_venue_owner and row.slot.facility.owner_id == user.pk
            if result["can_manage"]:
                result["registrants"] = list(row.entries.values_list("player__display_name", flat=True))
        return Response(result)


class TournamentVenues(AccountView):
    def get(self, request):
        host_only(request.user)
        venues = host_venues().prefetch_related("sports").order_by("name", "pk")
        rows = [
            {
                "id": str(venue.pk),
                "name": venue.name,
                "own": request.user.is_venue_owner and venue.owner_id == request.user.pk,
                "sports": [{"slug": sport.slug, "name": sport.name} for sport in venue.sports.all()],
            }
            for venue in venues
        ]
        return Response(sorted(rows, key=lambda row: not row["own"]))


class OrganizerTournaments(AccountView):
    def get(self, request):
        host_only(request.user)
        return Response([data(row) for row in tournament_rows().filter(organizer=request.user)[:100]])

    @transaction.atomic
    def post(self, request):
        host_only(request.user, verified=True)
        form = parsed(TournamentInput, request.data)
        slot = get_object_or_404(
            Slot.objects.select_related("facility"), pk=form["slot_id"], is_published=True,
            facility__in=host_venues(),
        )
        validate_interval(slot.facility, slot.starts_at, slot.ends_at)
        sport = get_object_or_404(slot.facility.sports, slug=form["sport"])
        row = Tournament.objects.create(
            organizer=request.user, slot=slot, sport=sport, starts_at=slot.starts_at, ends_at=slot.ends_at,
            name=form["name"], description=form["description"], capacity=form["capacity"],
        )
        # An owner hosting on their own venue has nobody else to ask.
        if request.user.is_venue_owner and slot.facility.owner_id == request.user.pk:
            approve(row, request.user)
        row.entry_count = 0
        return Response(data(row), status=201)


class OwnerTournaments(AccountView):
    permission_classes = [OwnerOnly]

    def get(self, request):
        return Response([
            data(row) for row in tournament_rows().filter(slot__facility__owner=request.user)[:100]
        ])


def approve(row, user):
    if not user.is_venue_owner or row.slot.facility.owner_id != user.pk:
        raise DomainError(403, "FORBIDDEN", "Only this venue owner may approve the tournament.")
    if row.state != TournamentState.PENDING:
        raise DomainError(409, "INVALID_STATE", "This request has already been reviewed.")
    owner = owner_lock(user.pk)
    venue = facility_lock(owner.pk, row.slot.facility_id)
    owner_and_venue_approved(owner, venue)
    slot = Slot.objects.select_for_update().filter(pk=row.slot_id).first()
    if slot is None or not slot.is_published or (slot.starts_at, slot.ends_at) != (row.starts_at, row.ends_at):
        raise slot_conflict("The requested slot has changed. Submit a new request.")
    organizer_ok = row.organizer.is_active and row.organizer.is_verified
    if venue.is_sample or not venue.sports.filter(pk=row.sport_id).exists() or not organizer_ok:
        raise DomainError(409, "INVALID_STATE", "This tournament can no longer be approved.")
    validate_interval(venue, slot.starts_at, slot.ends_at)
    claim = SlotClaim(
        facility=venue, slot=slot, kind=ClaimKind.TOURNAMENT, starts_at=slot.starts_at, ends_at=slot.ends_at,
    )
    save_interval(claim)
    row.claim = claim
    row.state = TournamentState.OPEN
    row.save(update_fields=["claim", "state"])


def change_registration(row, user, join):
    if user.role != Role.PLAYER:
        raise DomainError(403, "FORBIDDEN", "A player account is required to enter a tournament.")
    if (
        row.state != TournamentState.OPEN or row.starts_at <= timezone.now()
        or not public_rows().filter(pk=row.pk).exists()
    ):
        raise DomainError(409, "REGISTRATION_CLOSED", "Tournament registration is closed.")
    existing = row.entries.filter(player=user)
    if not join:
        existing.delete()
    elif not existing.exists():
        if row.entries.count() >= row.capacity:
            raise DomainError(409, "CAPACITY_FULL", "This tournament is full.")
        Entry.objects.create(tournament=row, player=user)


class TournamentAction(AccountView):
    @transaction.atomic
    def post(self, request, pk, action):
        if action in {"join", "leave"}:
            player_lock(request.user.pk)
        row = get_object_or_404(Tournament.objects.select_for_update(), pk=pk)
        user = request.user
        instant = timezone.now()
        if action == "approve":
            approve(row, user)
        elif action in {"join", "leave"}:
            change_registration(row, user, action == "join")
        elif action == "close" and row.organizer_id == user.pk and row.state == TournamentState.OPEN:
            row.state = TournamentState.CLOSED
            row.save(update_fields=["state"])
        elif action == "cancel" and (
            row.organizer_id == user.pk or (user.is_venue_owner and row.slot.facility.owner_id == user.pk)
        ) and row.starts_at > instant:
            if row.claim_id:
                SlotClaim.objects.filter(pk=row.claim_id, released_at__isnull=True).update(released_at=instant)
            row.state = TournamentState.CANCELLED
            row.save(update_fields=["state"])
        else:
            raise DomainError(403, "FORBIDDEN", "This tournament action is unavailable.")
        row.entry_count = row.entries.count()
        return Response(data(row))
