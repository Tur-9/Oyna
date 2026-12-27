"""Who hears about a change in a match that players organise."""

from uuid import uuid4

from apps.operations.models import NoticeKind
from apps.operations.notifications import notify

from .models import SeatStatus

ACTIVE_SEATS = (SeatStatus.CONFIRMED, SeatStatus.PENDING, SeatStatus.RESERVE)


def tell(game, recipients, kind, detail=""):
    notify(
        recipients, kind, f"game:{game.pk}:{uuid4().hex[:12]}", game.title,
        f"/player-games/{game.pk}", detail[:160],
    )


def seated(game):
    return list(game.seats.filter(status__in=ACTIVE_SEATS).values_list("player_id", flat=True))


def cancelled(game):
    tell(game, seated(game), NoticeKind.PLAYER_GAME_CANCELLED)
