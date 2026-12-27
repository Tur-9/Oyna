from datetime import timedelta

from django.conf import settings

from apps.facilities.schedule import iso_utc

from .models import BookingStatus

CANCELLATION_WINDOW = timedelta(hours=2)


def booking_period(booking, now):
    if booking.status == BookingStatus.CANCELLED:
        return "cancelled"
    return "completed" if booking.claim.ends_at <= now else "upcoming"


def booking_data(booking, now, *, owner_view=False):
    claim = booking.claim
    deadline = claim.starts_at - CANCELLATION_WINDOW
    data = {
        "id": str(booking.pk),
        "type": "GROUP" if booking.match_id else "MANUAL" if booking.created_by_id else "PRIVATE",
        "is_demo": booking.is_demo,
        "match_id": str(booking.match_id) if booking.match_id else None,
        "status": booking.status,
        "period": booking_period(booking, now),
        "facility_id": str(claim.facility_id),
        "slot_id": str(claim.slot_id) if claim.slot_id else None,
        "starts_at": iso_utc(claim.starts_at),
        "ends_at": iso_utc(claim.ends_at),
        "duration_minutes": int((claim.ends_at - claim.starts_at).total_seconds() // 60),
        "total_price_kzt": booking.total_price_kzt,
        "created_at": iso_utc(booking.created_at),
        "cancelled_at": iso_utc(booking.cancelled_at) if booking.cancelled_at else None,
        "cancel_until": iso_utc(deadline) if not booking.match_id else None,
        "can_cancel": not owner_view
        and not booking.match_id
        and booking.status == BookingStatus.CONFIRMED
        and now <= deadline,
        "split_payment_enabled": (
            not owner_view and (settings.DEMO_BOOKING or settings.MOCK_PAYMENTS) and not booking.match_id
        ),
        "facility": booking.venue_snapshot,
    }
    if owner_view:
        data["player_display_name"] = booking.player.display_name if booking.player_id else None
        own = booking.player_id is not None and booking.player_id == claim.facility.owner_id
        game = getattr(booking, "player_game", None) if own else None
        data.update(
            own_match=own,
            player_game_id=str(game.pk) if game else None,
            source=booking.source,
            customer_name=booking.customer_name,
            customer_phone=booking.customer_phone,
            comment=booking.comment,
            can_edit=bool(booking.created_by_id) and booking.status == BookingStatus.CONFIRMED,
            # Entries added by hand can be removed at any time. A customer's booking only before it ends.
            can_owner_cancel=not booking.match_id
            and booking.status == BookingStatus.CONFIRMED
            and (bool(booking.created_by_id) or claim.ends_at > now),
        )
    return data
