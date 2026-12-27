from django.db.models import Count, Q

from apps.facilities.schedule import iso_utc

from .models import CAPACITY, MatchStatus, ParticipationStatus, PaymentStatus


def with_counts(query):
    return query.annotate(
        player_count=Count("participations", filter=Q(participations__released_at__isnull=True))
    )


def count_players(match):
    if hasattr(match, "player_count"):
        return match.player_count
    return match.participations.filter(released_at__isnull=True).count()


def match_data(match, now, *, owner_view=False):
    claim = match.claim
    venue = claim.facility
    players = count_players(match)
    can_join = match.status == MatchStatus.OPEN and now < match.cutoff_at
    result = {
        "id": str(match.pk),
        "title": match.title,
        "facility_id": str(venue.pk),
        "facility_name": venue.name,
        "city": venue.city.name,
        "is_sample": venue.is_sample,
        "starts_at": iso_utc(claim.starts_at),
        "ends_at": iso_utc(claim.ends_at),
        "cutoff_at": iso_utc(match.cutoff_at),
        "server_now": iso_utc(now),
        "status": match.status,
        "capacity": CAPACITY,
        "minimum_players": CAPACITY,
        "player_count": players,
        "remaining_places": CAPACITY - players if can_join else 0,
        "accepting_joins": can_join,
        "total_price_kzt": match.total_price_kzt,
    }
    if owner_view:
        result["needs_review"] = match.needs_review
    return result


def participation_data(participation, now):
    match = participation.match
    payment = getattr(participation, "payment", None)
    result = {
        "participation_id": str(participation.pk),
        "participation_status": participation.status,
        "match_id": str(match.pk),
        "match_status": match.status,
        "player_count": count_players(match),
        "joined_at": iso_utc(participation.joined_at),
        "released_at": iso_utc(participation.released_at) if participation.released_at else None,
        "can_leave": (
            participation.released_at is None and match.status == MatchStatus.OPEN and now < match.cutoff_at
        ),
    }
    # A place bought before places became free keeps its payment on record.
    if payment and payment.status in (PaymentStatus.SUCCESS, PaymentStatus.REFUNDED):
        result["payment_status"] = payment.status
        result["amount_kzt"] = payment.amount_kzt
    if match.status == MatchStatus.CONFIRMED and participation.status == ParticipationStatus.PAID:
        result["booking_id"] = str(match.booking.pk)
    return result
