from uuid import uuid4

from django.conf import settings
from django.db import models


class TournamentState(models.TextChoices):
    PENDING = "PENDING", "Awaiting venue approval"
    OPEN = "OPEN", "Registration open"
    CLOSED = "CLOSED", "Registration closed"
    CANCELLED = "CANCELLED", "Cancelled"


class Tournament(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT)
    sport = models.ForeignKey("facilities.Sport", on_delete=models.PROTECT)
    claim = models.OneToOneField("facilities.SlotClaim", null=True, blank=True, on_delete=models.PROTECT)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=1500, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField()
    state = models.CharField(max_length=9, choices=TournamentState, default=TournamentState.PENDING)
    # Team sports only: captains register whole teams and capacity counts teams.
    by_teams = models.BooleanField(default=False, db_default=False)
    # Football only, such as 5x5.
    game_format = models.CharField(max_length=5, blank=True, default="", db_default="")
    # Zero is free. Paid entry uses the mock payment; a team pays once, through its captain.
    entry_fee_kzt = models.PositiveIntegerField(default=0, db_default=0)
    # Hash of the password of a private tournament, empty for a public one.
    access_password = models.CharField(max_length=128, blank=True, default="", db_default="")
    # Kept through a new approval, so that editing does not reopen registration.
    registration_closed = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ("starts_at", "pk")
        constraints = [
            models.CheckConstraint(condition=models.Q(capacity__range=(2, 128)), name="valid_tournament_capacity"),
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="valid_tournament_times"),
            models.CheckConstraint(
                condition=models.Q(state__in=[TournamentState.PENDING, TournamentState.CANCELLED])
                | models.Q(state__in=[TournamentState.OPEN, TournamentState.CLOSED], claim__isnull=False),
                name="approved_tournaments_require_a_claim",
            ),
        ]


class TeamEntry(models.Model):
    tournament = models.ForeignKey(Tournament, related_name="teams", on_delete=models.PROTECT)
    team = models.ForeignKey("community.Team", on_delete=models.PROTECT)
    registered_at = models.DateTimeField(auto_now_add=True)
    paid_kzt = models.PositiveIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ("registered_at", "pk")
        constraints = [
            models.UniqueConstraint(fields=("tournament", "team"), name="one_entry_per_tournament_team"),
        ]


class Entry(models.Model):
    tournament = models.ForeignKey(Tournament, related_name="entries", on_delete=models.PROTECT)
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registered_at = models.DateTimeField(auto_now_add=True)
    paid_kzt = models.PositiveIntegerField(default=0, db_default=0)
    # Set when the player is in through a team, so that withdrawing the team removes its roster.
    team_entry = models.ForeignKey(TeamEntry, null=True, blank=True, related_name="roster", on_delete=models.CASCADE)

    class Meta:
        ordering = ("registered_at", "pk")
        constraints = [
            models.UniqueConstraint(fields=("tournament", "player"), name="one_entry_per_tournament_player"),
        ]
