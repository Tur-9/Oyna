"""Who stands where on the pitch of a match that players organise."""

from config.errors import DomainError

from .models import SeatStatus


def layout(row):
    """Place of every confirmed player by id. A player without a place of their own takes the first free one."""
    players = [(row.booking.player_id, row.host_place)] if row.host_plays else []
    players += list(
        row.seats.filter(status=SeatStatus.CONFIRMED)
        .order_by("created_at", "pk")
        .values_list("player_id", "place")
    )
    places, taken = {}, set()
    for player, place in players:
        if place and place <= row.capacity and place not in taken:
            places[player] = place
            taken.add(place)
    free = (number for number in range(1, row.capacity + 1) if number not in taken)
    for player, _ in players:
        if player not in places:
            # A player counted a moment after the capacity was read has no spot to show yet.
            if (number := next(free, None)) is not None:
                places[player] = number
    return places


def store(row, player, place):
    if player == row.booking.player_id:
        row.host_place = place
        row.save(update_fields=["host_place"])
    else:
        row.seats.filter(player_id=player).update(place=place)


def settle(row):
    """Write down everyone's place, so that nobody moves when somebody else arrives or leaves."""
    places = layout(row)
    stored = dict(row.seats.filter(status=SeatStatus.CONFIRMED).values_list("player_id", "place"))
    if row.host_plays:
        stored[row.booking.player_id] = row.host_place
    changed = [player for player, place in places.items() if stored[player] != place]
    # Cleared first, so that two players can never hold one place even for a moment.
    for player in changed:
        store(row, player, None)
    for player in changed:
        store(row, player, places[player])
    return places


def take(row, player, place):
    """Move a confirmed player, on a match locked by the caller."""
    places = settle(row)
    if place > row.capacity or any(other != player and at == place for other, at in places.items()):
        raise DomainError(409, "PLACE_TAKEN", "Somebody already stands there. Choose another place.")
    store(row, player, place)
