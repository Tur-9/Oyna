from uuid import uuid4

from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts.models import OwnerStatus, Role, User
from apps.accounts.serializers import StrictSerializer
from apps.bookings.models import Booking, BookingStatus
from apps.bookings.services import venue_lock
from apps.community.models import MembershipRequest, RequestState, Team
from apps.facilities.catalog_cache import invalidate_catalog
from apps.facilities.management_api import AdminView, facility_review, owner_summary, parsed
from apps.facilities.models import Facility, SlotClaim, VerificationStatus
from apps.matches import notices
from apps.matches.models import MockPayment, OpenMatch, PaymentStatus, PlayerGame
from apps.matches.player_games import booking_live, cancel_game
from apps.splits.models import PaymentState, SplitEvent, SplitPayment
from apps.tournaments.models import TeamEntry, Tournament, TournamentState
from config.errors import DomainError

from .inbox import paginated
from .models import AuditEntry, Complaint, NoticeKind, ReportState, Review, ReviewState
from .notifications import audit, notify
from .reviews import Text, review_data


class TableQuery(StrictSerializer):
    q = serializers.CharField(max_length=120, allow_blank=True, default="")
    state = serializers.CharField(max_length=24, allow_blank=True, default="")
    role = serializers.ChoiceField(Role.values, required=False)
    target = serializers.UUIDField(required=False)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


class ConfirmedDecision(StrictSerializer):
    confirmed = serializers.BooleanField()
    reason = Text(max_length=500, min_length=3)

    def validate_confirmed(self, value):
        if not value:
            raise serializers.ValidationError("Confirm this action before submitting.")
        return value


class AccountDecision(ConfirmedDecision):
    active = serializers.BooleanField()


class RemovalDecision(ConfirmedDecision):
    # Short enough to reach the people concerned whole, in their notification.
    reason = Text(max_length=160, min_length=3)


class ReviewDecision(ConfirmedDecision):
    state = serializers.ChoiceField(ReviewState.values)


class ReportDecision(ConfirmedDecision):
    state = serializers.ChoiceField((ReportState.RESOLVED, ReportState.DISMISSED))


def user_data(user):
    return {
        "id": user.pk,
        "display_name": user.display_name,
        "email": user.email,
        "role": user.role,
        "active": user.is_active,
        "owner_status": user.owner_status,
        "organizer_status": user.organizer_status,
        "joined_at": user.date_joined,
    }


class Overview(AdminView):
    def get(self, request):
        users = User.objects.aggregate(count=Count("id"), active=Count("id", filter=Q(is_active=True)))
        return Response(
            {
                "users": users["count"],
                "active_users": users["active"],
                "public_facilities": Facility.objects.public().count(),
                "bookings": Booking.objects.count(),
                "matches": OpenMatch.objects.count(),
                "pending_owners": User.objects.filter(owner_status=OwnerStatus.PENDING).count(),
                "pending_facilities": Facility.objects.filter(
                    verification_status=VerificationStatus.PENDING
                ).count(),
                "open_reports": Complaint.objects.filter(state=ReportState.OPEN).count(),
                "visible_reviews": Review.objects.filter(state=ReviewState.VISIBLE).count(),
            }
        )


class Users(AdminView):
    def get(self, request):
        filters = parsed(TableQuery, request.query_params.dict())
        rows = User.objects.only(
            "id", "display_name", "email", "role", "is_active", "owner_status", "organizer_status", "date_joined"
        )
        if q := filters["q"]:
            rows = rows.filter(Q(email__icontains=q) | Q(display_name__icontains=q))
        if role := filters.get("role"):
            rows = rows.filter(role=role)
        if state := filters["state"]:
            if state not in ("active", "suspended"):
                raise serializers.ValidationError({"state": ["Choose active or suspended."]})
            rows = rows.filter(is_active=state == "active")
        return paginated(request, rows.order_by("-date_joined", "id"), user_data)


class AccountState(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        data = parsed(AccountDecision, request.data)
        user = get_object_or_404(User.objects.select_for_update(no_key=True), pk=pk)
        if user.role == Role.ADMIN:
            raise DomainError(
                403, "PROTECTED_ACCOUNT", "Administrator access is managed outside this workspace."
            )
        if user.is_active != data["active"]:
            previous = "ACTIVE" if user.is_active else "SUSPENDED"
            user.is_active = data["active"]
            if not user.is_active:
                user.auth_epoch += 1
            user.save(update_fields=["is_active", "auth_epoch"])
            audit(
                request.user,
                "ACCOUNT_STATE",
                "user",
                user.pk,
                previous,
                "ACTIVE" if user.is_active else "SUSPENDED",
                data["reason"],
            )
        return Response(user_data(user))


def player_match_record(row):
    claim = row.booking.claim
    active = row.cancelled_at is None and row.booking.status == BookingStatus.CONFIRMED
    state = "CANCELLED" if not active else "UPCOMING" if claim.starts_at > timezone.now() else "FINISHED"
    return {
        "id": row.pk, "title": row.title, "facility": row.booking.venue_snapshot["name"],
        "owner": row.booking.player.display_name, "state": state,
        "starts_at": claim.starts_at, "ends_at": claim.ends_at,
    }


def tournament_record(row):
    over = row.state != TournamentState.CANCELLED and row.ends_at <= timezone.now()
    return {
        "id": row.pk, "title": row.name, "facility": row.facility.name, "owner": row.organizer.display_name,
        "state": "FINISHED" if over else row.state, "starts_at": row.starts_at, "ends_at": row.ends_at,
    }


def team_record(row):
    return {
        "id": row.pk, "title": row.name, "facility": row.city.name, "owner": row.captain.display_name,
        "state": "REMOVED" if row.removed_at else "ACTIVE",
    }


def community_rows(resource, q, status):
    now = timezone.now()
    if resource == "player-matches":
        rows = PlayerGame.objects.select_related("booking__claim", "booking__player")
        if q:
            rows = rows.filter(Q(title__icontains=q) | Q(booking__player__display_name__icontains=q))
        active = Q(cancelled_at__isnull=True, booking__status=BookingStatus.CONFIRMED)
        states = {
            "UPCOMING": active & Q(booking__claim__starts_at__gt=now),
            "FINISHED": active & Q(booking__claim__starts_at__lte=now),
            "CANCELLED": ~active,
        }
        order, serialize = ("-booking__claim__starts_at", "pk"), player_match_record
    elif resource == "tournaments":
        rows = Tournament.objects.select_related("facility", "organizer")
        if q:
            rows = rows.filter(Q(name__icontains=q) | Q(organizer__display_name__icontains=q))
        states = {
            state: Q(state=state) if state == TournamentState.CANCELLED else Q(state=state, ends_at__gt=now)
            for state in TournamentState.values
        }
        states["FINISHED"] = ~Q(state=TournamentState.CANCELLED) & Q(ends_at__lte=now)
        order, serialize = ("-starts_at", "pk"), tournament_record
    else:
        rows = Team.objects.select_related("city", "captain")
        if q:
            rows = rows.filter(Q(name__icontains=q) | Q(captain__display_name__icontains=q))
        states = {"ACTIVE": Q(removed_at__isnull=True), "REMOVED": Q(removed_at__isnull=False)}
        order, serialize = ("name", "pk"), team_record
    if status:
        if status not in states:
            raise serializers.ValidationError({"state": ["Choose a listed state."]})
        rows = rows.filter(states[status])
    return rows.order_by(*order), serialize


def removal_notice(recipients, title, location, reason):
    notify(recipients, NoticeKind.ADMIN_REMOVED, f"removed:{uuid4().hex}", title, location, reason)


class CancelPlayerMatch(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        data = parsed(RemovalDecision, request.data)
        ref = get_object_or_404(PlayerGame.objects.select_related("booking__claim__facility"), pk=pk)
        venue = ref.booking.claim.facility
        if venue.owner_id == ref.booking.player_id:
            venue_lock(venue.pk)
        row = PlayerGame.objects.select_for_update().get(pk=pk)
        row.booking = Booking.objects.select_for_update().get(pk=row.booking_id)
        now = timezone.now()
        if row.cancelled_at or not booking_live(row, now):
            raise DomainError(409, "INVALID_TRANSITION", "Only an upcoming match can be cancelled.")
        players = [row.booking.player_id, *notices.seated(row)]
        cancel_game(row, now, tell=False)
        removal_notice(players, row.title, f"/player-games/{row.pk}", data["reason"])
        audit(request.user, "MATCH_CANCELLED", "player_match", row.pk, "UPCOMING", "CANCELLED", data["reason"])
        return Response(player_match_record(row))


class CancelTournament(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        data = parsed(RemovalDecision, request.data)
        row = get_object_or_404(Tournament.objects.select_for_update(), pk=pk)
        now = timezone.now()
        if row.state == TournamentState.CANCELLED or row.ends_at <= now:
            raise DomainError(409, "INVALID_TRANSITION", "This tournament is already over.")
        if row.claim_id:
            SlotClaim.objects.filter(pk=row.claim_id, released_at__isnull=True).update(released_at=now)
        previous, row.state = row.state, TournamentState.CANCELLED
        row.save(update_fields=["state"])
        players = [row.organizer_id, row.facility.owner_id, *row.entries.values_list("player_id", flat=True)]
        removal_notice(players, row.name, f"/tournaments/{row.pk}", data["reason"])
        audit(request.user, "TOURNAMENT_CANCELLED", "tournament", row.pk, previous, row.state, data["reason"])
        return Response(tournament_record(row))


class RemoveTeam(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        data = parsed(RemovalDecision, request.data)
        row = get_object_or_404(Team.objects.select_for_update(no_key=True), pk=pk)
        if row.removed_at:
            raise DomainError(409, "INVALID_TRANSITION", "This team has already been removed.")
        now = timezone.now()
        row.removed_at = now
        row.save(update_fields=["removed_at"])
        MembershipRequest.objects.filter(team=row, status=RequestState.PENDING).update(
            status=RequestState.WITHDRAWN, decided_at=now
        )
        # The team leaves coming tournaments, and its roster goes with the entry.
        entries = TeamEntry.objects.filter(team=row, tournament__starts_at__gt=now)
        organizers = list(entries.values_list("tournament__organizer_id", flat=True))
        entries.delete()
        members = list(row.memberships.filter(left_at__isnull=True).values_list("player_id", flat=True))
        removal_notice([*members, *organizers], row.name, "/community/teams", data["reason"])
        audit(request.user, "TEAM_REMOVED", "team", row.pk, "ACTIVE", "REMOVED", data["reason"])
        return Response(team_record(row))


def filtered(rows, key, value, options):
    if value:
        if value not in options:
            raise serializers.ValidationError({"state": ["Choose a listed state."]})
        return rows.filter(**{key: value})
    return rows


class AdminTable(AdminView):
    def get(self, request, resource):
        data = parsed(TableQuery, request.query_params.dict())
        q, status = data["q"], data["state"]
        if resource in ("player-matches", "tournaments", "teams"):
            rows, serialize = community_rows(resource, q, status)
            return paginated(request, rows, serialize)
        if resource == "owners":
            rows = User.objects.filter(owner_status__isnull=False).order_by("display_name", "id")
            if q:
                rows = rows.filter(Q(display_name__icontains=q) | Q(email__icontains=q))
            return paginated(
                request, filtered(rows, "owner_status", status, OwnerStatus.values), owner_summary
            )
        if resource == "facilities":
            rows = (
                Facility.objects.filter(owner__isnull=False).select_related("owner", "city")
                .prefetch_related("sports", "photos")
                .order_by("name", "id")
            )
            if q:
                rows = rows.filter(Q(name__icontains=q) | Q(city__name__icontains=q))
            return paginated(
                request,
                filtered(rows, "verification_status", status, VerificationStatus.values),
                facility_review,
            )
        if resource == "bookings":
            rows = Booking.objects.select_related("claim__facility", "player")
            if q:
                rows = rows.filter(
                    Q(claim__facility__name__icontains=q) | Q(player__display_name__icontains=q)
                )
            return paginated(request, filtered(rows, "status", status, BookingStatus.values), booking_record)
        if resource == "reviews":
            rows = Review.objects.select_related("booking__claim__facility", "author")
            if target := data.get("target"):
                rows = rows.filter(pk=target)
            if q:
                rows = rows.filter(Q(text__icontains=q) | Q(booking__claim__facility__name__icontains=q))
            return paginated(request, filtered(rows, "state", status, ReviewState.values), review_record)
        if resource == "reports":
            rows = Complaint.objects.select_related(
                "reporter", "review__booking__claim__facility", "facility"
            )
            if q:
                rows = rows.filter(reason__icontains=q)
            return paginated(request, filtered(rows, "state", status, ReportState.values), complaint_record)
        if resource == "split-payments":
            rows = SplitPayment.objects.select_related(
                "share__group__booking__claim__facility", "share__player"
            )
            rows = rows.prefetch_related(
                Prefetch("events", queryset=SplitEvent.objects.order_by("-happened_at", "-pk")[:20])
            ).order_by("-id")
            if q:
                rows = rows.filter(
                    Q(share__group__booking__claim__facility__name__icontains=q)
                    | Q(share__player__display_name__icontains=q)
                )
            return paginated(request, filtered(rows, "status", status, PaymentState.values), split_record)
        if resource == "match-payments":
            rows = MockPayment.objects.select_related(
                "participation__player", "participation__match__claim__facility"
            )
            rows = rows.prefetch_related("events").order_by("-created_at", "-id")
            if q:
                rows = rows.filter(
                    Q(participation__match__claim__facility__name__icontains=q)
                    | Q(participation__player__display_name__icontains=q)
                )
            return paginated(request, filtered(rows, "status", status, PaymentStatus.values), payment_record)
        rows = AuditEntry.objects.select_related("actor")
        if q:
            rows = rows.filter(Q(action__icontains=q) | Q(reason__icontains=q))
        return paginated(request, rows, audit_record)


def booking_record(row):
    return {
        "id": row.pk,
        "facility": row.claim.facility.name,
        "player": row.player.display_name if row.player_id else None,
        "type": "GROUP" if row.match_id else "PRIVATE",
        "status": row.status,
        "total_price_kzt": row.total_price_kzt,
        "starts_at": row.claim.starts_at,
        "ends_at": row.claim.ends_at,
        "cancelled_at": row.cancelled_at,
    }


def review_record(row):
    return dict(
        review_data(row, row.author.display_name),
        facility=row.booking.claim.facility.name,
        booking_id=row.booking_id,
    )


def complaint_record(row):
    return {
        "id": row.pk,
        "reason": row.reason,
        "state": row.state,
        "resolution": row.resolution,
        "reporter": row.reporter.display_name,
        "review_id": row.review_id,
        "facility_id": row.facility_id,
        "facility": row.facility.name if row.facility_id else row.review.booking.claim.facility.name,
        "created_at": row.created_at,
        "resolved_at": row.resolved_at,
    }


def split_record(row):
    return {
        "id": row.pk,
        "status": row.status,
        "amount_kzt": row.share.amount_kzt,
        "facility": row.share.group.booking.claim.facility.name,
        "player": row.share.player.display_name,
        "events": [{"kind": event.kind, "at": event.happened_at} for event in row.events.all()],
    }


def payment_record(row):
    return {
        "id": row.pk,
        "status": row.status,
        "amount_kzt": row.amount_kzt,
        "facility": row.participation.match.claim.facility.name,
        "player": row.participation.player.display_name,
        "events": [{"kind": event.event_type, "at": event.created_at} for event in row.events.all()],
    }


def audit_record(row):
    return {
        "id": row.pk,
        "action": row.action,
        "actor": row.actor.display_name,
        "target_id": row.target_id,
        "target_type": row.target_type,
        "previous": row.previous,
        "current": row.current,
        "reason": row.reason,
        "created_at": row.created_at,
    }


class ModerateReview(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        data = parsed(ReviewDecision, request.data)
        row = get_object_or_404(
            Review.objects.select_for_update(of=("self",)).select_related("booking__claim__facility"), pk=pk
        )
        previous = row.state
        if previous != data["state"]:
            if previous == ReviewState.REMOVED:
                raise DomainError(409, "REVIEW_REMOVED", "Removal is final.")
            row.state = data["state"]
            row.save(update_fields=["state"])
            invalidate_catalog()
            entry = audit(
                request.user, "REVIEW_MODERATION", "review", row.pk, previous, row.state, data["reason"]
            )
            notify(
                [row.author_id],
                NoticeKind.REVIEW_MODERATED,
                f"review:{entry.pk}",
                row.booking.claim.facility.name,
                f"/facilities/{row.booking.claim.facility_id}/reviews",
                row.state,
            )
        return Response(review_record(row))


class ResolveComplaint(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        data = parsed(ReportDecision, request.data)
        row = get_object_or_404(Complaint.objects.select_for_update(), pk=pk)
        if row.state != data["state"]:
            if row.state != ReportState.OPEN:
                raise DomainError(409, "INVALID_TRANSITION", "This report has already been closed.")
            row.state = data["state"]
            row.resolution = data["reason"]
            row.resolved_at = timezone.now()
            row.save(update_fields=["state", "resolution", "resolved_at"])
            audit(
                request.user, "REPORT_DECISION", "report", row.pk, ReportState.OPEN, row.state, data["reason"]
            )
        return Response(complaint_record(row))
