"""What each kind of account may do. The rules live here and nowhere else.

- Player: books and plays.
- Organizer (approved): runs tournaments only, does not book or play.
- Owner (approved): runs venues, tournaments and matches, and plays elsewhere like a player.
  An account approved as both organizer and owner counts as an owner.
- Admin: moderates, does not book or play.

What an account already booked or joined stays visible and cancellable whatever its role is now.
"""

from django.conf import settings
from django.db.models import Q

from config.errors import DomainError

from .models import OwnerStatus, Role


def organizer_only(user):
    return user.organizer_status == OwnerStatus.APPROVED and user.owner_status != OwnerStatus.APPROVED


def can_play(user):
    """Join matches and teams, enter tournaments, share the cost of a booking."""
    return user.role != Role.ADMIN and not organizer_only(user)


def playing_q(prefix=""):
    """`can_play` as a database filter, for people someone else is about to add."""
    organizer = Q(**{f"{prefix}organizer_status": OwnerStatus.APPROVED}) & ~Q(
        **{f"{prefix}owner_status": OwnerStatus.APPROVED}
    )
    return ~Q(**{f"{prefix}role": Role.ADMIN}) & ~organizer


def can_book(user):
    """Demo mode opens booking to every account that plays. Otherwise it stays with players."""
    return can_play(user) and (settings.DEMO_BOOKING or user.role == Role.PLAYER)


def require_play(user):
    if organizer_only(user):
        raise DomainError(403, "FORBIDDEN", "Organizer accounts run tournaments and cannot book or play.")
    if not can_play(user):
        raise DomainError(403, "FORBIDDEN", "A player account is required to manage reservations.")
