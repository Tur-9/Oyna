from datetime import datetime, timedelta
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.capabilities import PLAYER_ROLES, playing_q, require_play
from apps.accounts.private_access import (
    PasswordInput,
    make_password,
    password_field,
    require_unlock,
    unlock,
    unlocked,
)
from apps.accounts.serializers import StrictSerializer
from apps.accounts.views import AccountView
from apps.bookings.services import player_lock
from apps.community.models import Team
from apps.facilities.management_api import OwnerOnly, parsed
from apps.facilities.models import ClaimKind, Facility, SlotClaim, Sport
from apps.facilities.schedule import ALMATY, accepting, active_claims, iso_utc, overlaps, working_hours
from apps.facilities.scheduling_service import (
    facility_lock,
    owner_and_venue_approved,
    owner_lock,
    save_interval,
    slot_conflict,
)
from apps.facilities.sport_rules import FORMAT_SPORTS, TEAM_SPORTS
from apps.matches.models import GameFormat
from apps.operations.models import NoticeKind
from apps.operations.notifications import notify
from apps.payments.holds import release_expired_holds
from config.errors import DomainError

from .models import Entry, TeamEntry, Tournament, TournamentState

MAX_DAYS = 14
MAX_FEE = 1_000_000


class TournamentInput(StrictSerializer):
    venue_id = serializers.UUIDField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    start_time = serializers.TimeField()
    sport = serializers.SlugField(max_length=50)
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(max_length=1500, allow_blank=True, default="")
    capacity = serializers.IntegerField(min_value=2, max_value=128)
    by_teams = serializers.BooleanField(required=False)
    game_format = serializers.ChoiceField(choices=GameFormat.values, allow_blank=True, required=False)

    entry_fee_kzt = serializers.IntegerField(min_value=0, max_value=MAX_FEE, required=False)
    is_private = serializers.BooleanField(required=False)
    password = password_field(required=False, allow_blank=False)

    def validate(self, attrs):
        if not 0 <= (attrs["end_date"] - attrs["start_date"]).days < MAX_DAYS:
            raise serializers.ValidationError({"end_date": ["A tournament lasts from 1 to 14 days."]})
        return attrs


def sport_options(form, sport, row=None):
    """The team and format choices that make sense for this sport. Omitted ones keep their value."""
    by_teams = form.get("by_teams", bool(row and row.by_teams and sport.slug in TEAM_SPORTS))
    game_format = form.get("game_format", row.game_format if row and sport.slug in FORMAT_SPORTS else "")
    if by_teams and sport.slug not in TEAM_SPORTS:
        raise DomainError(409, "NOT_A_TEAM_SPORT", "This sport is not played by teams.")
    if game_format and sport.slug not in FORMAT_SPORTS:
        raise DomainError(409, "NO_GAME_FORMAT", "Only football has a game format.")
    return by_teams, game_format


def mock_payments():
    return settings.DEMO_BOOKING or settings.MOCK_PAYMENTS


def fee_option(form, row=None):
    fee = form.get("entry_fee_kzt", row.entry_fee_kzt if row else 0)
    if fee and fee != (row.entry_fee_kzt if row else 0) and not mock_payments():
        raise DomainError(503, "PAYMENT_DISABLED", "Online payment is not available.")
    return fee


def access_option(form, row=None):
    """The hash to store. A private tournament keeps its password until a new one is given."""
    current = row.access_password if row else ""
    if not form.get("is_private", bool(current or form.get("password"))):
        return ""
    if password := form.get("password"):
        return make_password(password)
    if not current:
        raise DomainError(409, "PASSWORD_NEEDED", "Set a password for a private tournament.")
    return current


def may_open(request, row):
    """Whether a private tournament's details are shown to this visitor."""
    if not row.access_password:
        return True
    user = request.user
    if user.is_authenticated and (
        row.organizer_id == user.pk
        or (user.is_venue_owner and row.facility.owner_id == user.pk)
        or row.entries.filter(player=user).exists()
        or row.teams.filter(team__captain=user).exists()
    ):
        return True
    return unlocked(request, "tournament", row.pk, row.access_password)


def locked_data(row):
    """All that a private tournament tells someone without the password."""
    return {
        "id": str(row.pk), "name": row.name, "sport": row.sport.slug, "sport_name": row.sport.name,
        "state": row.state, "upcoming": row.starts_at > timezone.now(), "is_private": True, "locked": True,
    }


def charge(row, form):
    """Take the mock entry fee. Returns what was paid; raises before anything is saved."""
    fee = row.entry_fee_kzt
    if not fee:
        return 0
    if not mock_payments():
        raise DomainError(503, "PAYMENT_DISABLED", "Online payment is not available.")
    if "outcome" not in form:
        raise DomainError(402, "PAYMENT_REQUIRED", "Pay the entry fee to register.")
    if form.get("amount_kzt") != fee:
        raise DomainError(409, "PRICE_CHANGED", "The price changed. Review it before paying.")
    if form["outcome"] == "failure":
        raise DomainError(409, "PAYMENT_FAILED", "The mock payment failed. You were not registered.")
    return fee


def min_players(row):
    """A football team needs enough players to fill the pitch: 5 for 5x5, 11 for 11x11."""
    return int(row.game_format.split("x")[0]) if row.by_teams and row.game_format else 0


def taken(row):
    """How much of the capacity is used: teams or single players."""
    return row.teams.count() if row.by_teams else row.entries.count()


def whole_days(venue, first, last):
    """The interval a tournament occupies: opening on the first day to closing on the last."""
    days = (first + timedelta(days=offset) for offset in range((last - first).days + 1))
    if not all(accepting(venue, day) for day in days):
        raise DomainError(409, "VENUE_CLOSED", "The venue does not take bookings on one of these days.")
    opens_at, closes_at = working_hours(venue)
    starts_at = datetime.combine(first, opens_at, ALMATY)
    if starts_at <= timezone.now():
        raise DomainError(409, "DATES_PASSED", "Choose days that have not started yet.")
    return starts_at, datetime.combine(last, closes_at, ALMATY)


def announced_start(venue, day, start_time):
    """When play begins on the first day. The venue itself is held from opening time."""
    opens_at, closes_at = working_hours(venue)
    if not opens_at <= start_time < closes_at:
        raise DomainError(409, "OUTSIDE_HOURS", "The start time must be within the venue's working hours.")
    return datetime.combine(day, start_time, ALMATY)


def require_free(venue, starts_at, ends_at):
    if overlaps(active_claims(venue.pk), starts_at, ends_at).exists():
        raise slot_conflict("These days already have bookings. Choose other days.")


class SeenRequest(StrictSerializer):
    """What the owner was looking at, so that a request edited meanwhile is not approved unseen."""

    venue_id = serializers.UUIDField(required=False)
    sport = serializers.SlugField(required=False)
    starts_at = serializers.DateTimeField(required=False)
    ends_at = serializers.DateTimeField(required=False)


def require_unchanged(row, seen):
    current = {"venue_id": row.facility_id, "sport": row.sport.slug, "starts_at": row.starts_at,
               "ends_at": row.ends_at}
    if any(current[field] != value for field, value in seen.items()):
        raise DomainError(409, "REQUEST_CHANGED", "The request has changed. Reload the page and check it again.")


def tournament_rows():
    return Tournament.objects.select_related("facility", "sport", "organizer").annotate(
        player_count=Count("entries", distinct=True), team_count=Count("teams", distinct=True)
    )


def public_rows():
    return tournament_rows().filter(
        state__in=[TournamentState.OPEN, TournamentState.CLOSED],
        facility__in=Facility.objects.public(),
        organizer__is_active=True,
    )


def data(row):
    count = getattr(row, "team_count" if row.by_teams else "player_count", None)
    return {
        "id": str(row.pk),
        "name": row.name,
        "description": row.description,
        "capacity": row.capacity,
        "entry_count": taken(row) if count is None else count,
        "by_teams": row.by_teams, "min_players": min_players(row),
        "entry_fee_kzt": row.entry_fee_kzt,
        "is_private": bool(row.access_password),
        "game_format": row.game_format,
        "state": row.state,
        "starts_at": iso_utc(row.starts_at),
        "ends_at": iso_utc(row.ends_at),
        "upcoming": row.starts_at > timezone.now(),
        "sport": row.sport.slug,
        "sport_name": row.sport.name,
        "facility_id": str(row.facility_id),
        "facility_name": row.facility.name,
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
        rows = public_rows().filter(ends_at__gt=timezone.now())[:100]
        # Private ones go last and by name, so their place in the list says nothing about their dates.
        hidden = sorted((row for row in rows if row.access_password), key=lambda row: row.name)
        return Response(
            [data(row) for row in rows if not row.access_password] + [locked_data(row) for row in hidden]
        )


def refuse_organizer(row, user):
    if row.organizer_id == user.pk:
        raise DomainError(403, "ORGANIZER_CANNOT_ENTER", "You organize this tournament, so you cannot take part in it.")


def roster_players(team, organizer_id):
    """The team's members, and those of them who may be entered. An earlier entry is never withdrawn by role.

    The tournament's organizer is never added, though they may belong to the team.
    """
    members = team.memberships.filter(left_at__isnull=True, player__is_active=True)
    return tuple(
        set(rows.values_list("player_id", flat=True)) for rows in (members, members.filter(playing_q("player__")).exclude(player_id=organizer_id))
    )


def roster_outdated(entry, team):
    members, players = roster_players(team, entry.tournament.organizer_id)
    entered = set(entry.roster.values_list("player_id", flat=True))
    return bool(players - entered or entered - members)


class TournamentDetail(AccountView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        row = public_rows().filter(pk=pk).first()
        user = request.user
        if row is None and user.is_authenticated:
            row = tournament_rows().filter(
                Q(organizer=user) | Q(facility__owner=user)
                | Q(pk__in=Entry.objects.filter(player=user).values("tournament_id")), pk=pk
            ).first()
        if row is None:
            raise DomainError(404, "NOT_FOUND", "This tournament is unavailable.")
        if not may_open(request, row):
            return Response(locked_data(row))
        result = {**data(row), "organizer_name": row.organizer.display_name}
        if user.is_authenticated:
            own = row.entries.filter(player=user).select_related("team_entry").first()
            result["joined"] = own is not None
            if own and not own.team_entry:
                result["paid_kzt"] = own.paid_kzt
            result["can_manage"] = row.organizer_id == user.pk
            result["can_review"] = user.is_venue_owner and row.facility.owner_id == user.pk
            result["can_edit"] = result["can_manage"] and editable(row)
            if result["can_manage"]:
                result["registrants"] = list(row.entries.values_list("player__display_name", flat=True))
            if row.by_teams:
                registered = {entry.team_id: entry for entry in row.teams.all()}
                mine = Team.objects.filter(Q(sport=row.sport) | Q(pk__in=registered), captain=user, removed_at__isnull=True)
                result["my_teams"] = [
                    {
                        "id": str(team.pk),
                        "name": team.name,
                        "registered": team.pk in registered,
                        "paid_kzt": registered[team.pk].paid_kzt if team.pk in registered else 0,
                        "outdated": team.pk in registered and roster_outdated(registered[team.pk], team),
                    }
                    for team in mine
                ]
        if row.by_teams:
            result["teams"] = []
            for entry in row.teams.filter(team__removed_at__isnull=True).select_related("team").annotate(players=Count("roster")):
                team = {"id": str(entry.team_id), "name": entry.team.name, "player_count": entry.players}
                # Only those who can act on a short roster are told about it.
                if user.is_authenticated and user.pk in (row.organizer_id, entry.team.captain_id):
                    team["missing"] = max(min_players(row) - entry.players, 0)
                result["teams"].append(team)
        return Response(result)

    @transaction.atomic
    def patch(self, request, pk):
        host_only(request.user, verified=True)
        form = parsed(TournamentInput, request.data)
        row = get_object_or_404(Tournament.objects.select_for_update(), pk=pk, organizer=request.user)
        edit(row, request.user, form)
        return Response(data(row))


def editable(row):
    return row.state != TournamentState.CANCELLED and row.starts_at > timezone.now()


def request_approval(row, venue):
    # A fresh key each time, so that a changed request is announced again.
    notify(
        [venue.owner_id], NoticeKind.TOURNAMENT_REQUEST, f"tournament-request:{row.pk}:{uuid4().hex[:8]}",
        row.name, "/tournaments?tab=requests", venue.name,
    )


def announce_change(row):
    notify(
        row.entries.values_list("player_id", flat=True), NoticeKind.TOURNAMENT_CHANGED,
        f"tournament-changed:{row.pk}:{uuid4().hex[:8]}", row.name, f"/tournaments/{row.pk}",
    )


def tell_roster(row, players):
    """A captain acts for the players, so each of them hears about it."""
    notify(
        players, NoticeKind.TOURNAMENT_TEAM, f"tournament-team:{row.pk}:{uuid4().hex[:8]}", row.name,
        f"/tournaments/{row.pk}",
    )


def edit(row, user, form):
    if not editable(row):
        raise DomainError(409, "INVALID_STATE", "This tournament can no longer be edited.")
    sport = get_object_or_404(Sport, slug=form["sport"])
    by_teams, game_format = sport_options(form, sport, row)
    if row.entries.exists() or row.teams.exists():
        if by_teams != row.by_teams or (by_teams and sport.pk != row.sport_id):
            raise DomainError(409, "ENTRIES_EXIST", "Entries are already registered, so this cannot change.")
        if form["capacity"] < taken(row):
            raise DomainError(409, "CAPACITY_BELOW_ENTRIES", "More entries than that are already registered.")
        if form.get("entry_fee_kzt", row.entry_fee_kzt) != row.entry_fee_kzt:
            raise DomainError(409, "ENTRIES_EXIST", "Entries are already registered, so this cannot change.")
    fee, access = fee_option(form, row), access_option(form, row)
    start = row.starts_at.astimezone(ALMATY)
    first, last = form["start_date"], form["end_date"]
    moved = (form["venue_id"], first, last) != (
        row.facility_id, start.date(), row.ends_at.astimezone(ALMATY).date()
    )
    venue = get_object_or_404(host_venues(), pk=form["venue_id"]) if moved else row.facility
    own = user.is_venue_owner and venue.owner_id == user.pk
    # Another venue's owner agreed to particular days and a sport, so changing either asks them again.
    redo = moved or (not own and sport.pk != row.sport_id)
    retimed = form["start_time"] != start.time()
    reformatted = game_format != row.game_format
    row.name, row.description, row.capacity = form["name"], form["description"], form["capacity"]
    row.sport, row.by_teams, row.game_format = sport, by_teams, game_format
    row.entry_fee_kzt, row.access_password = fee, access
    if not redo:
        if retimed:
            # Without a claim the venue's hours may have changed since the request.
            if not row.claim_id:
                _, row.ends_at = whole_days(venue, first, last)
            row.starts_at = announced_start(venue, first, form["start_time"])
            if row.starts_at <= timezone.now():
                raise DomainError(409, "DATES_PASSED", "Choose days that have not started yet.")
        row.save()
        if retimed or reformatted:
            announce_change(row)
        return
    if row.claim_id:
        SlotClaim.objects.filter(pk=row.claim_id, released_at__isnull=True).update(released_at=timezone.now())
    if own:
        venue = facility_lock(owner_lock(user.pk).pk, venue.pk)
    else:
        release_expired_holds(venue.pk)
    held_from, row.ends_at = whole_days(venue, first, last)
    row.starts_at = announced_start(venue, first, form["start_time"])
    require_free(venue, held_from, row.ends_at)
    row.facility, row.claim, row.state = venue, None, TournamentState.PENDING
    row.save()
    if own:
        approve(row, user)
    else:
        request_approval(row, venue)
    announce_change(row)


class TournamentVenues(AccountView):
    def get(self, request):
        host_only(request.user)
        venues = host_venues().prefetch_related("sports").order_by("name", "pk")
        rows = [
            {
                "id": str(venue.pk),
                "name": venue.name,
                "own": request.user.is_venue_owner and venue.owner_id == request.user.pk,
                "opens_at": working_hours(venue)[0].strftime("%H:%M"),
                "closes_at": working_hours(venue)[1].strftime("%H:%M"),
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
        venue = get_object_or_404(host_venues(), pk=form["venue_id"])
        # Only an owner publishing at once needs the venue locked. A request is checked again on approval,
        # and locking another owner's row here could deadlock two owners requesting each other's venues.
        if request.user.is_venue_owner and venue.owner_id == request.user.pk:
            venue = facility_lock(owner_lock(request.user.pk).pk, venue.pk)
        else:
            release_expired_holds(venue.pk)
        held_from, ends_at = whole_days(venue, form["start_date"], form["end_date"])
        starts_at = announced_start(venue, form["start_date"], form["start_time"])
        require_free(venue, held_from, ends_at)
        # Any sport may be proposed: the venue owner decides by approving the request.
        sport = get_object_or_404(Sport, slug=form["sport"])
        by_teams, game_format = sport_options(form, sport)
        row = Tournament.objects.create(
            entry_fee_kzt=fee_option(form), access_password=access_option(form),
            by_teams=by_teams, game_format=game_format, organizer=request.user, facility=venue, sport=sport, starts_at=starts_at, ends_at=ends_at,
            name=form["name"], description=form["description"], capacity=form["capacity"],
        )
        # An owner hosting on their own venue has nobody else to ask.
        if request.user.is_venue_owner and venue.owner_id == request.user.pk:
            approve(row, request.user)
        else:
            request_approval(row, venue)
        return Response(data(row), status=201)


class OwnerTournaments(AccountView):
    permission_classes = [OwnerOnly]

    def get(self, request):
        rows = tournament_rows().filter(facility__owner=request.user)
        if request.query_params.get("pending") == "1":
            rows = rows.filter(state=TournamentState.PENDING, starts_at__gt=timezone.now())
        return Response([{**data(row), "organizer_name": row.organizer.display_name} for row in rows[:100]])


def approve(row, user):
    if not user.is_venue_owner or row.facility.owner_id != user.pk:
        raise DomainError(403, "FORBIDDEN", "Only this venue owner may approve the tournament.")
    if row.state != TournamentState.PENDING:
        raise DomainError(409, "INVALID_STATE", "This request has already been reviewed.")
    owner = owner_lock(user.pk)
    venue = facility_lock(owner.pk, row.facility_id)
    owner_and_venue_approved(owner, venue)
    organizer_ok = row.organizer.is_active and row.organizer.is_verified
    if venue.is_sample or not organizer_ok:
        raise DomainError(409, "INVALID_STATE", "This tournament can no longer be approved.")
    # Recomputed, because the working hours may have changed since the request.
    start = row.starts_at.astimezone(ALMATY)
    held_from, row.ends_at = whole_days(venue, start.date(), row.ends_at.astimezone(ALMATY).date())
    row.starts_at = announced_start(venue, start.date(), start.time())
    require_free(venue, held_from, row.ends_at)
    claim = SlotClaim(facility=venue, kind=ClaimKind.TOURNAMENT, starts_at=held_from, ends_at=row.ends_at)
    save_interval(claim)
    row.claim = claim
    row.state = TournamentState.CLOSED if row.registration_closed else TournamentState.OPEN
    row.save(update_fields=["claim", "state", "starts_at", "ends_at"])


def require_registration_open(row, join):
    # A player may also leave while a changed tournament waits for the venue again.
    withdrawing = not join and row.state == TournamentState.PENDING
    if row.starts_at <= timezone.now() or not (
        withdrawing or (row.state == TournamentState.OPEN and public_rows().filter(pk=row.pk).exists())
    ):
        raise DomainError(409, "REGISTRATION_CLOSED", "Tournament registration is closed.")


def change_registration(row, user, join, form):
    if user.role not in PLAYER_ROLES:
        raise DomainError(403, "FORBIDDEN", "A player account is required to enter a tournament.")
    if row.by_teams:
        raise DomainError(409, "TEAMS_ONLY", "This tournament is entered by teams. The captain registers the team.")
    if join:
        require_play(user)
    require_registration_open(row, join)
    existing = row.entries.filter(player=user)
    if not join:
        existing.delete()
    elif not existing.exists():
        refuse_organizer(row, user)
        if row.entries.count() >= row.capacity:
            raise DomainError(409, "CAPACITY_FULL", "This tournament is full.")
        Entry.objects.create(tournament=row, player=user, paid_kzt=charge(row, form))


class PaymentChoice(StrictSerializer):
    outcome = serializers.ChoiceField(choices=("success", "failure"), required=False)
    amount_kzt = serializers.IntegerField(min_value=0, required=False)


class TeamChoice(PaymentChoice):
    team_id = serializers.UUIDField()


def change_team_registration(row, user, team_id, join, form):
    # The lock keeps the roster still while it is copied into the tournament.
    team = get_object_or_404(Team.objects.select_for_update(no_key=True), pk=team_id, removed_at__isnull=True)
    if team.captain_id != user.pk:
        raise DomainError(403, "CAPTAIN_REQUIRED", "Only this team's captain can manage it.")
    if not row.by_teams:
        raise DomainError(409, "PLAYERS_ONLY", "This tournament is entered by single players.")
    if join:
        require_play(user)
    require_registration_open(row, join)
    entry = row.teams.filter(team=team).first()
    if not join:
        if entry:
            tell_roster(row, entry.roster.values_list("player_id", flat=True))
            entry.delete()
        return
    members, players = roster_players(team, row.organizer_id)
    if entry:
        # Registering again brings the roster up to date with the team.
        current = set(entry.roster.values_list("player_id", flat=True))
        if row.entries.filter(player_id__in=players - current).exists():
            raise DomainError(409, "PLAYER_ALREADY_ENTERED", "A player of this team is already registered.")
        entry.roster.exclude(player_id__in=members).delete()
        Entry.objects.bulk_create(
            Entry(tournament=row, player_id=player, team_entry=entry) for player in players - current
        )
        tell_roster(row, (players - current) | (current - members))
        return
    refuse_organizer(row, user)
    if team.sport_id != row.sport_id:
        raise DomainError(409, "WRONG_SPORT", "The team plays a different sport.")
    if row.teams.count() >= row.capacity:
        raise DomainError(409, "CAPACITY_FULL", "This tournament is full.")
    if row.entries.filter(player_id__in=players).exists():
        raise DomainError(409, "PLAYER_ALREADY_ENTERED", "A player of this team is already registered.")
    if len(players) < min_players(row):
        raise DomainError(409, "ROSTER_TOO_SMALL", "The team has too few players for this format.")
    entry = TeamEntry.objects.create(tournament=row, team=team, paid_kzt=charge(row, form))
    Entry.objects.bulk_create(Entry(tournament=row, player_id=player, team_entry=entry) for player in players)
    tell_roster(row, players)


class TournamentUnlock(AccountView):
    # Not atomic: a wrong password must still be counted.
    def post(self, request, pk):
        form = parsed(PasswordInput, request.data)
        row = get_object_or_404(public_rows().exclude(access_password=""), pk=pk)
        unlock(request, "tournament", row.pk, form["password"], row.access_password)
        return Response(status=204)


class TournamentAction(AccountView):
    @transaction.atomic
    def post(self, request, pk, action):
        if action in {"join", "leave"}:
            player_lock(request.user.pk)
        row = get_object_or_404(Tournament.objects.select_for_update(), pk=pk)
        user = request.user
        instant = timezone.now()
        if action in {"join", "leave", "join-team", "leave-team"} and not may_open(request, row):
            require_unlock(request, "tournament", row.pk, row.access_password)
        if action == "approve":
            seen = parsed(SeenRequest, request.data)
            if row.facility.owner_id == user.pk:
                require_unchanged(row, seen)
            approve(row, user)
        elif action in {"join", "leave"}:
            change_registration(row, user, action == "join", parsed(PaymentChoice, request.data))
        elif action in {"join-team", "leave-team"}:
            form = parsed(TeamChoice, request.data)
            change_team_registration(row, user, form["team_id"], action == "join-team", form)
        elif action == "close" and row.organizer_id == user.pk and row.state == TournamentState.OPEN:
            row.state = TournamentState.CLOSED
            row.registration_closed = True
            row.save(update_fields=["state", "registration_closed"])
        elif action == "cancel" and (
            row.organizer_id == user.pk or (user.is_venue_owner and row.facility.owner_id == user.pk)
        ) and row.starts_at > instant:
            if row.claim_id:
                SlotClaim.objects.filter(pk=row.claim_id, released_at__isnull=True).update(released_at=instant)
            row.state = TournamentState.CANCELLED
            row.save(update_fields=["state"])
        else:
            raise DomainError(403, "FORBIDDEN", "This tournament action is unavailable.")
        return Response(data(row))
