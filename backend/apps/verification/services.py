from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.accounts.models import OwnerStatus, Role, User
from apps.facilities.models import Facility, VerificationStatus
from apps.operations.models import NoticeKind
from apps.operations.notifications import audit, notify
from config.errors import DomainError

from .documents import MAX_DOCUMENTS, MAX_DOCUMENTS_PER_ACCOUNT, encrypt, read_upload
from .models import (
    BusinessType,
    DocumentKind,
    RequestKind,
    RequestStatus,
    VerificationDocument,
    VerificationRequest,
)

AUDIT_ACTION = "VERIFICATION"
AUDIT_TARGET = "verification"


def missing_documents(request):
    present = {document.kind for document in request.documents.all()}
    required = []
    if request.kind == RequestKind.OWNER:
        required.append(DocumentKind.IDENTITY)
        if request.business_type in (BusinessType.IE, BusinessType.LLP):
            required.append(DocumentKind.BUSINESS_REGISTRATION)
    elif request.kind == RequestKind.FACILITY:
        required.append(DocumentKind.FACILITY_RIGHT)
    return [kind.value for kind in required if kind not in present]


def _record(actor, request, previous, reason):
    audit(actor, AUDIT_ACTION, AUDIT_TARGET, request.pk, previous, request.status, reason)


def _lock_user(user_id):
    return User.objects.select_for_update(no_key=True).get(pk=user_id)


def _mirror(user, request):
    """Account capabilities follow the latest state of the matching request."""
    if request.kind == RequestKind.OWNER:
        user.owner_status = request.status
        user.owner_review_reason = request.admin_comment
        user.save(update_fields=["owner_status", "owner_review_reason"])
    elif request.kind == RequestKind.ORGANIZER:
        user.organizer_status = request.status
        user.save(update_fields=["organizer_status"])


@transaction.atomic
def submit(user_id, kind, fields, *, facility_id=None):
    """Create a request, or correct and resubmit the existing one."""
    user = _lock_user(user_id)
    if user.role == Role.ADMIN:
        raise DomainError(403, "FORBIDDEN", "Administrators cannot request verification.")
    facility = None
    if kind == RequestKind.FACILITY:
        if user.owner_status is None:
            raise DomainError(403, "FORBIDDEN", "Apply as a venue owner first.")
        facility = get_object_or_404(Facility.objects.select_for_update(), pk=facility_id, owner_id=user.pk)
    request = VerificationRequest.objects.select_for_update().filter(
        user=user, kind=kind, facility=facility
    ).first()
    # Approved data is locked: an administrator has to reopen it before it can change.
    if request and request.status == RequestStatus.APPROVED:
        raise DomainError(409, "INVALID_TRANSITION", "An approved verification cannot be edited.")
    if request is None and kind == RequestKind.OWNER and user.owner_status == OwnerStatus.APPROVED:
        raise DomainError(409, "INVALID_TRANSITION", "This account is already verified.")
    previous = request.status if request else ""
    if request is None:
        request = VerificationRequest(user=user, kind=kind, facility=facility)
    for name, value in fields.items():
        setattr(request, name, value)
    request.revision += 1
    request.status = RequestStatus.PENDING
    request.admin_comment = ""
    request.consented_at = timezone.now()
    request.decided_at = request.decided_by = None
    request.save()
    _mirror(user, request)
    if facility and facility.verification_status != VerificationStatus.PENDING:
        facility.verification_status = VerificationStatus.PENDING
        facility.review_reason = ""
        facility.save(update_fields=["verification_status", "review_reason", "updated_at"])
    _record(user, request, previous, "Submitted by the applicant.")
    return request


def _touch(request):
    VerificationRequest.objects.filter(pk=request.pk).update(revision=F("revision") + 1, updated_at=timezone.now())


def _editable_request(user_id, request_id):
    _lock_user(user_id)
    # Filtering by owner makes another user's id indistinguishable from a missing one.
    request = get_object_or_404(
        VerificationRequest.objects.select_for_update(), pk=request_id, user_id=user_id
    )
    if request.status == RequestStatus.APPROVED:
        raise DomainError(409, "INVALID_TRANSITION", "Documents of an approved verification are locked.")
    return request


@transaction.atomic
def add_document(user_id, request_id, kind, upload):
    request = _editable_request(user_id, request_id)
    total = VerificationDocument.objects.filter(request__user_id=user_id).count()
    if request.documents.count() >= MAX_DOCUMENTS or total >= MAX_DOCUMENTS_PER_ACCOUNT:
        raise DomainError(409, "DOCUMENT_LIMIT", "Remove a document before adding another one.")
    filename, content_type, data = read_upload(upload)
    _touch(request)
    return VerificationDocument.objects.create(
        request=request, kind=kind, filename=filename, content_type=content_type,
        size=len(data), encrypted_data=encrypt(data),
    )


@transaction.atomic
def delete_document(user_id, request_id, document_id):
    request = _editable_request(user_id, request_id)
    get_object_or_404(VerificationDocument.objects.defer("encrypted_data"), pk=document_id, request=request).delete()
    _touch(request)


@transaction.atomic
def decide(admin, request_id, decision, comment, revision):
    ref = get_object_or_404(VerificationRequest, pk=request_id)
    user = _lock_user(ref.user_id)
    facility = (
        Facility.objects.select_for_update().get(pk=ref.facility_id) if ref.facility_id else None
    )
    request = VerificationRequest.objects.select_for_update().get(pk=request_id)
    # Rejecting needs no token when the caller has none; approving always does.
    if revision != request.revision and (revision is not None or decision == RequestStatus.APPROVED):
        raise DomainError(
            409, "APPLICATION_CHANGED", "The application changed. Reload it and review it again."
        )
    venue_status = VerificationStatus.PENDING if decision == RequestStatus.REVISION_REQUIRED else decision
    # A venue edit can return a venue to review while its proof stays approved.
    if (request.status, request.admin_comment) == (decision, comment) and (
        facility is None or facility.verification_status == venue_status
    ):
        return request
    if decision == RequestStatus.APPROVED:
        if not user.is_active:
            raise DomainError(409, "INVALID_TRANSITION", "Reactivate the account before approving it.")
        if missing_documents(request):
            raise DomainError(409, "DOCUMENTS_REQUIRED", "Required documents are missing.")
        if facility:
            if facility.owner_id != user.pk or user.owner_status != OwnerStatus.APPROVED:
                raise DomainError(403, "OWNER_NOT_APPROVED", "Approve the venue owner first.")
            if not facility.is_active or not facility.sports.exists():
                raise DomainError(
                    409, "INVALID_TRANSITION", "An active venue with at least one sport is required."
                )
    previous = request.status
    venue_changed = facility is not None and facility.verification_status != venue_status
    request.status = decision
    request.admin_comment = comment
    request.decided_at = timezone.now()
    request.decided_by = admin
    request.save()
    _mirror(user, request)
    if facility:
        facility.verification_status = venue_status
        facility.review_reason = comment
        facility.save(update_fields=["verification_status", "review_reason", "updated_at"])
    _record(admin, request, previous, comment)
    if previous != decision or venue_changed:
        kind, title, location = {
            RequestKind.OWNER: (NoticeKind.OWNER_DECIDED, "Owner account", "/verification"),
            RequestKind.ORGANIZER: (NoticeKind.ORGANIZER_DECIDED, "Organizer account", "/verification"),
            RequestKind.FACILITY: (NoticeKind.FACILITY_DECIDED, facility and facility.name, "/verification"),
        }[request.kind]
        notify([user.pk], kind, f"verification:{request.pk}:{request.decided_at.timestamp()}", title, location, decision)
    return request


def facility_changed(facility, actor):
    """Changed identifying details are no longer covered by what was submitted or approved."""
    for request in VerificationRequest.objects.select_for_update().filter(facility=facility):
        previous = request.status
        request.revision += 1
        if previous == RequestStatus.APPROVED:
            request.status = RequestStatus.REVISION_REQUIRED
            request.admin_comment = "The facility details changed. Confirm the right to manage it again."
        request.save(update_fields=["status", "admin_comment", "revision", "updated_at"])
        if previous == RequestStatus.APPROVED:
            _record(actor, request, previous, request.admin_comment)
