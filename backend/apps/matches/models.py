from uuid import uuid4

from django.conf import settings
from django.db import models

CAPACITY = 10


class GameFormat(models.TextChoices):
    THREE = "3x3", "3 × 3"
    FOUR = "4x4", "4 × 4"
    FIVE = "5x5", "5 × 5"
    SIX = "6x6", "6 × 6"
    SEVEN = "7x7", "7 × 7"
    ELEVEN = "11x11", "11 × 11"


class GamePayment(models.TextChoices):
    CASH = "CASH", "Cash"
    TRANSFER = "TRANSFER", "Transfer"
    ONLINE = "ONLINE", "Online"  # Paid at once with a mock payment.


class SeatStatus(models.TextChoices):
    CONFIRMED = "CONFIRMED", "Confirmed"
    PENDING = "PENDING", "Pending approval"
    RESERVE = "RESERVE", "Reserve"
    REMOVED = "REMOVED", "Removed by host"
    LEFT = "LEFT", "Left"


class PlayerGame(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    booking = models.OneToOneField("bookings.Booking", on_delete=models.PROTECT, related_name="player_game")
    title = models.CharField(max_length=100)
    capacity = models.PositiveSmallIntegerField()
    game_format = models.CharField(max_length=5, choices=GameFormat, default=GameFormat.FIVE)
    field_type = models.CharField(max_length=24, blank=True)
    surface = models.CharField(max_length=24, blank=True)
    skill = models.CharField(max_length=24, blank=True)
    competitive = models.BooleanField(default=False)
    invite_only = models.BooleanField(default=False)
    invite_code = models.UUIDField(default=uuid4, editable=False)
    require_approval = models.BooleanField(default=False)
    reserve_capacity = models.PositiveSmallIntegerField(default=0)
    payment_method = models.CharField(max_length=8, choices=GamePayment, default=GamePayment.CASH)
    automatic_split = models.BooleanField(default=False)
    player_price_kzt = models.PositiveIntegerField(default=0)
    signup_deadline = models.DateTimeField(null=True, blank=True)
    cancellation_deadline = models.DateTimeField(null=True, blank=True)
    comment = models.TextField(blank=True)
    # Whether the host takes one of the places. A venue owner may open a match without playing.
    host_plays = models.BooleanField(default=True, db_default=True)
    # Where the host stands on the pitch, counted from 1. Empty until places are given out.
    host_place = models.PositiveSmallIntegerField(null=True, blank=True)
    # Hash of the password of a private match, empty for a public one.
    access_password = models.CharField(max_length=128, blank=True, default="", db_default="")
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(null=True, auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(capacity__range=(2, 30)), name="valid_player_game_capacity"),
            models.CheckConstraint(condition=models.Q(reserve_capacity__lte=30), name="valid_player_game_reserve"),
        ]


class PlayerSeat(models.Model):
    game = models.ForeignKey(PlayerGame, related_name="seats", on_delete=models.PROTECT)
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=9, choices=SeatStatus, default=SeatStatus.CONFIRMED)
    created_at = models.DateTimeField(null=True, auto_now_add=True)
    # A mock payment for the place. Whether it was refunded follows from the seat and the match.
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_kzt = models.PositiveIntegerField(default=0, db_default=0)
    # Where a confirmed player stands on the pitch. It means nothing for any other status.
    place = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("game", "player"), name="one_seat_per_hosted_game_player"),
            models.UniqueConstraint(
                fields=("game", "place"),
                condition=models.Q(status=SeatStatus.CONFIRMED),
                name="one_confirmed_player_per_place",
            ),
        ]


class PlayerGameInvite(models.Model):
    """A friend asked into a match. They enter a private one without the password."""

    game = models.ForeignKey(PlayerGame, related_name="invites", on_delete=models.CASCADE)
    player = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("game", "player"), name="one_invite_per_game_player")]


class MatchStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    CONFIRMED = "CONFIRMED", "Confirmed"
    EXPIRED = "EXPIRED", "Expired"


class ParticipationStatus(models.TextChoices):
    # PENDING_PAYMENT is no longer written. PAID means the place is taken; joining costs nothing.
    PENDING_PAYMENT = "PENDING_PAYMENT", "Pending payment"
    PAID = "PAID", "Joined"
    RELEASED = "RELEASED", "Released"


class PaymentStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    SUCCESS = "SUCCESS", "Success"
    FAILED = "FAILED", "Failed"
    REFUNDED = "REFUNDED", "Refunded"


class OpenMatch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    claim = models.OneToOneField("facilities.SlotClaim", on_delete=models.PROTECT, related_name="open_match")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="open_matches")
    title = models.CharField(max_length=100)
    cutoff_at = models.DateTimeField()
    total_price_kzt = models.PositiveBigIntegerField()
    # Only matches published while players paid for their places have a share.
    price_per_player_kzt = models.PositiveBigIntegerField(null=True, blank=True)
    status = models.CharField(max_length=9, choices=MatchStatus, default=MatchStatus.OPEN)
    needs_review = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["status", "cutoff_at"], name="match_expiry_queue")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=MatchStatus.values), name="valid_match_status"
            ),
            models.CheckConstraint(
                condition=models.Q(total_price_kzt__gt=0), name="match_has_price"
            ),
        ]


class Participation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    match = models.ForeignKey(OpenMatch, on_delete=models.PROTECT, related_name="participations")
    player = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="match_participations"
    )
    seat = models.PositiveSmallIntegerField()
    status = models.CharField(
        max_length=15, choices=ParticipationStatus, default=ParticipationStatus.PAID
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=["player", "-joined_at"], name="participation_player_history")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(seat__gte=1, seat__lte=CAPACITY), name="valid_match_seat"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status__in=[ParticipationStatus.PENDING_PAYMENT, ParticipationStatus.PAID],
                        released_at__isnull=True,
                    )
                    | models.Q(status=ParticipationStatus.RELEASED, released_at__isnull=False)
                ),
                name="participation_release_state",
            ),
            models.UniqueConstraint(
                fields=["match", "player"],
                condition=models.Q(released_at__isnull=True),
                name="unique_active_match_player",
            ),
            models.UniqueConstraint(
                fields=["match", "seat"],
                condition=models.Q(released_at__isnull=True),
                name="unique_active_match_seat",
            ),
        ]


class MockPayment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    participation = models.OneToOneField(Participation, on_delete=models.PROTECT, related_name="payment")
    provider = models.CharField(max_length=4, default="MOCK", editable=False)
    amount_kzt = models.PositiveBigIntegerField()
    status = models.CharField(max_length=8, choices=PaymentStatus, default=PaymentStatus.PENDING)
    failure_reason = models.CharField(max_length=16, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(provider="MOCK", amount_kzt__gt=0), name="valid_mock_intent"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=PaymentStatus.PENDING, settled_at__isnull=True)
                    | models.Q(
                        status__in=[PaymentStatus.SUCCESS, PaymentStatus.FAILED, PaymentStatus.REFUNDED],
                        settled_at__isnull=False,
                    )
                ),
                name="mock_intent_settlement_state",
            ),
        ]


class EventType(models.TextChoices):
    SUCCESS = "SUCCESS", "Success"
    FAILED = "FAILED", "Failed"
    REFUND = "REFUND", "Refund"


class PaymentEvent(models.Model):
    payment = models.ForeignKey(MockPayment, on_delete=models.PROTECT, related_name="events")
    event_key = models.CharField(max_length=128, unique=True)
    event_type = models.CharField(max_length=7, choices=EventType)
    amount_kzt = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["created_at"], name="match_ledger_event_time")]
        constraints = [
            models.UniqueConstraint(fields=["payment", "event_type"], name="single_event_of_each_type"),
            models.CheckConstraint(
                condition=models.Q(event_type__in=EventType.values, amount_kzt__gt=0), name="valid_mock_event"
            ),
        ]
