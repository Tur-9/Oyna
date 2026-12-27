from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.accounts.models import OwnerStatus, Role, User
from apps.accounts.serializers import UserSerializer
from apps.accounts.views import AccountView
from apps.bookings.models import BookingStatus
from apps.operations.models import NoticeKind
from apps.operations.notifications import audit, notify
from apps.payments.holds import release_expired_holds
from apps.verification.models import RequestKind, VerificationRequest
from apps.verification.services import decide, facility_changed
from config.errors import DomainError

from .autoslots import resync, sync_day
from .models import ClaimKind, Facility, VerificationStatus
from .schedule import ALMATY, active_claims, calendar_data
from .scheduling_service import (
    change_slot,
    create_block,
    facility_lock,
    owner_lock,
    publish_slot,
    release_block,
    slot_conflict,
)
from .serializers import (
    BlockInput,
    CalendarQuery,
    FacilityInput,
    OwnedFacilitySerializer,
    ReviewInput,
    SlotInput,
)
from .taxonomy import home_city


class OwnerOnly(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_venue_owner


class AdminOnly(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == Role.ADMIN and request.user.is_staff


# Changing these never alters what was verified about the venue or what a customer already booked.
OPERATIONAL_FIELDS = {"slot_minutes", "working_days", "closed_dates", "bookings_enabled", "auto_schedule"}


def publishes_directly(owner):
    """In demo mode an approved owner's venue changes go live without a second review."""
    return settings.DEMO_BOOKING and owner.owner_status == OwnerStatus.APPROVED


def own_facilities(request):
    upcoming = Q(
        claims__booking__status=BookingStatus.CONFIRMED, claims__ends_at__gt=timezone.now()
    )
    return (
        Facility.objects.filter(owner_id=request.user.pk)
        .select_related("city")
        .prefetch_related("sports", "photos")
        .annotate(upcoming_bookings=Count("claims__booking", filter=upcoming))
        .order_by("created_at", "id")
    )


def parsed(serializer_class, data, **kwargs):
    form = serializer_class(data=data, **kwargs)
    form.is_valid(raise_exception=True)
    return form.validated_data


class OwnerView(AccountView):
    permission_classes = [OwnerOnly]


class OwnerFacilities(OwnerView):
    def get(self, request):
        return Response(OwnedFacilitySerializer(own_facilities(request), many=True).data)

    @transaction.atomic
    def post(self, request):
        data = parsed(FacilityInput, request.data)
        data.setdefault("city", home_city())
        sports = data.pop("sports")
        live = VerificationStatus.APPROVED if publishes_directly(request.user) else VerificationStatus.PENDING
        venue = Facility.objects.create(owner=request.user, verification_status=live, **data)
        venue.sports.set(sports)
        return Response(OwnedFacilitySerializer(venue).data, status=201)


class OwnerFacility(OwnerView):
    def get(self, request, pk):
        return Response(OwnedFacilitySerializer(get_object_or_404(own_facilities(request), pk=pk)).data)

    @transaction.atomic
    def patch(self, request, pk):
        owner = owner_lock(request.user.pk)
        venue = facility_lock(request.user.pk, pk)
        data = parsed(FacilityInput, request.data, instance=venue, partial=True)
        sports = data.pop("sports", None)
        sports_changed = sports is not None and set(venue.sports.all()) != set(sports)
        edits = {field: value for field, value in data.items() if value != getattr(venue, field)}
        if edits or sports_changed:
            now = timezone.now()
            direct = publishes_directly(owner)
            reviewed = not direct and (sports_changed or edits.keys() - OPERATIONAL_FIELDS)
            if reviewed and active_claims(venue.pk).filter(ends_at__gt=now).exists():
                raise slot_conflict(
                    "Release upcoming blocks or resolve other active claims before editing the venue."
                )
            for field, value in edits.items():
                setattr(venue, field, value)
            if {"opens_at", "closes_at"} & edits.keys():
                # A tournament holds the hours in force when it was approved, so wider hours would reopen its days.
                if active_claims(venue.pk).filter(kind=ClaimKind.TOURNAMENT, ends_at__gt=now).exists():
                    raise slot_conflict("Working hours cannot change while a tournament is booked.")
                for slot in venue.slots.filter(starts_at__gt=now, is_published=True, generated=False):
                    if (
                        slot.starts_at.astimezone(ALMATY).time() < venue.opens_at
                        or slot.ends_at.astimezone(ALMATY).time() > venue.closes_at
                    ):
                        raise slot_conflict(
                            "Update or withdraw published slots outside the proposed working hours first."
                        )
            if reviewed:
                if {"name", "address", "city", "latitude", "longitude"} & edits.keys():
                    facility_changed(venue, request.user)
                venue.verification_status = VerificationStatus.PENDING
                venue.review_reason = ""
            venue.save()
            if sports_changed:
                venue.sports.set(sports)
            if {"opens_at", "closes_at", "slot_minutes", "working_days", "closed_dates",
                    "bookings_enabled", "auto_schedule"} & edits.keys():
                resync(venue)
        return Response(OwnedFacilitySerializer(own_facilities(request).get(pk=venue.pk)).data)


class OwnerCalendar(OwnerView):
    def get(self, request, pk):
        venue = get_object_or_404(Facility, pk=pk, owner_id=request.user.pk)
        day = parsed(CalendarQuery, request.query_params.dict())["date"]
        release_expired_holds(venue.pk)
        sync_day(venue.pk, day)
        return Response(calendar_data(venue, day, private=True))


class OwnerSlots(OwnerView):
    def post(self, request, pk):
        return Response(publish_slot(request.user.pk, pk, parsed(SlotInput, request.data)), status=201)


class OwnerSlot(OwnerView):
    def patch(self, request, pk):
        return Response(change_slot(request.user.pk, pk, parsed(SlotInput, request.data, partial=True)))


class OwnerBlocks(OwnerView):
    def post(self, request, pk):
        body, status = create_block(
            request.user.pk, pk, parsed(BlockInput, request.data), request.headers.get("Idempotency-Key", "")
        )
        return Response(body, status=status)


class OwnerBlock(OwnerView):
    def delete(self, request, pk):
        release_block(request.user.pk, pk)
        return Response(status=204)


class AdminView(AccountView):
    permission_classes = [AdminOnly]


def owner_summary(owner):
    application = VerificationRequest.objects.filter(user=owner, kind=RequestKind.OWNER).first()
    return dict(
        UserSerializer(owner).data, review_reason=owner.owner_review_reason, is_active=owner.is_active,
        verification_revision=application and application.revision,
    )


class AdminOwners(AdminView):
    def get(self, request):
        owners = User.objects.filter(owner_status__isnull=False).order_by("display_name", "pk")
        if status := request.query_params.get("status"):
            if status not in OwnerStatus.values:
                raise ValidationError({"status": ["Choose a valid owner status."]})
            owners = owners.filter(owner_status=status)
        return Response([owner_summary(owner) for owner in owners])


class AdminOwnerDecision(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        owner = get_object_or_404(
            User.objects.select_for_update(), pk=pk, owner_status__isnull=False
        )
        data = parsed(ReviewInput, request.data)
        if data["decision"] == OwnerStatus.APPROVED and not owner.is_active:
            raise DomainError(
                409, "INVALID_TRANSITION", "Reactivate the owner before approving this account."
            )
        application = VerificationRequest.objects.filter(user=owner, kind=RequestKind.OWNER).first()
        if application:
            # One decision path: document checks and history live with the request.
            decide(request.user, application.pk, data["decision"], data["reason"], data.get("revision"))
            owner.refresh_from_db()
            return Response(owner_summary(owner))
        if data["decision"] == OwnerStatus.APPROVED and owner.owner_status != OwnerStatus.APPROVED:
            raise DomainError(409, "VERIFICATION_REQUIRED", "The owner has not submitted a verification request.")
        previous = owner.owner_status
        if (previous, owner.owner_review_reason) == (data["decision"], data["reason"]):
            return Response(owner_summary(owner))
        owner.owner_status = data["decision"]
        owner.owner_review_reason = data["reason"]
        owner.save(update_fields=["owner_status", "owner_review_reason"])
        entry = audit(
            request.user, "OWNER_DECISION", "owner", owner.pk, previous, owner.owner_status, data["reason"]
        )
        if previous != owner.owner_status:
            notify(
                [owner.pk],
                NoticeKind.OWNER_DECIDED,
                f"approval:{entry.pk}",
                "Owner account",
                "/profile",
                owner.owner_status,
            )
        return Response(owner_summary(owner))


def facility_review(venue):
    application = VerificationRequest.objects.filter(user=venue.owner_id, facility=venue).first()
    return dict(
        OwnedFacilitySerializer(venue).data, owner=owner_summary(venue.owner),
        verification_revision=application and application.revision,
    )


class AdminFacilities(AdminView):
    def get(self, request):
        query = Facility.objects.filter(owner__isnull=False).select_related("owner", "city")
        query = query.prefetch_related("sports", "photos")
        if status := request.query_params.get("verification_status"):
            if status not in VerificationStatus.values:
                raise ValidationError({"verification_status": ["Choose a valid facility status."]})
            query = query.filter(verification_status=status)
        return Response([facility_review(venue) for venue in query])


class AdminFacilityDecision(AdminView):
    @transaction.atomic
    def post(self, request, pk):
        ref = get_object_or_404(Facility, pk=pk, owner__isnull=False)
        owner = User.objects.select_for_update().get(pk=ref.owner_id)
        venue = get_object_or_404(Facility.objects.select_for_update(), pk=pk)
        data = parsed(ReviewInput, request.data)
        if data["decision"] == VerificationStatus.APPROVED:
            if not owner.is_active or owner.owner_status != OwnerStatus.APPROVED:
                raise DomainError(403, "OWNER_NOT_APPROVED", "Approve the venue owner first.")
            if not venue.is_active or not venue.sports.exists():
                raise DomainError(
                    409, "INVALID_TRANSITION", "An active venue with at least one sport is required."
                )
        application = VerificationRequest.objects.filter(user=owner, facility=venue).first()
        if application:
            decide(request.user, application.pk, data["decision"], data["reason"], data.get("revision"))
            venue.refresh_from_db()
            return Response(facility_review(venue))
        if data["decision"] == VerificationStatus.APPROVED and venue.verification_status != data["decision"]:
            raise DomainError(
                409, "VERIFICATION_REQUIRED", "Proof of the right to manage this facility has not been submitted."
            )
        previous = venue.verification_status
        if (previous, venue.review_reason) == (data["decision"], data["reason"]):
            return Response(facility_review(venue))
        venue.verification_status = data["decision"]
        venue.review_reason = data["reason"]
        venue.save(update_fields=["verification_status", "review_reason", "updated_at"])
        entry = audit(
            request.user,
            "FACILITY_DECISION",
            "facility",
            venue.pk,
            previous,
            venue.verification_status,
            data["reason"],
        )
        if previous != venue.verification_status:
            notify(
                [owner.pk],
                NoticeKind.FACILITY_DECIDED,
                f"approval:{entry.pk}",
                venue.name,
                "/owner/facilities",
                venue.verification_status,
            )
        return Response(facility_review(venue))
