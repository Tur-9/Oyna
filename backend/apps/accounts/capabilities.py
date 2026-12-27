"""What each kind of account may do. The rules live here and nowhere else.

- Player: books and plays.
- Organizer (approved): runs tournaments only, does not book or play.
- Owner: runs venues, tournaments and matches once approved, and plays elsewhere like a player.
  An account approved as both organizer and owner counts as an owner.
- Admin: moderates, does not book or play.

What an account already booked or joined stays visible and cancellable whatever its role is now.
"""

from django.conf import settings
from django.db.models import Q

from config.errors import DomainError

from .models import OwnerStatus, Role

# Accounts that use the player features. An owner plays like anyone else away from their own venue.
PLAYER_ROLES = (Role.PLAYER, Role.OWNER)


def organizer_only(user):
    return user.organizer_status == OwnerStatus.APPROVED and user.owner_status != OwnerStatus.APPROVED


def can_play(user):
    """Join matches and teams, enter tournaments."""
    return user.role != Role.ADMIN and not organizer_only(user)


def playing_q(prefix=""):
    """`can_play` as a database filter, for people someone else is about to add."""
    organizer = Q(**{f"{prefix}organizer_status": OwnerStatus.APPROVED}) & ~Q(
        **{f"{prefix}owner_status": OwnerStatus.APPROVED}
    )
    return ~Q(**{f"{prefix}role": Role.ADMIN}) & ~organizer


def can_book(user):
    """Demo mode opens booking to every account that plays. Otherwise it stays with players."""
    return can_play(user) and (settings.DEMO_BOOKING or user.role in PLAYER_ROLES)


def require_play(user):
    if organizer_only(user):
        raise DomainError(403, "FORBIDDEN", "Organizer accounts run tournaments and cannot book or play.")
    if not can_play(user):
        raise DomainError(403, "FORBIDDEN", "A player account is required to manage reservations.")
