from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import Q


class RequestKind(models.TextChoices):
    ORGANIZER = "ORGANIZER", "Organizer"
    OWNER = "OWNER", "Venue owner"
    FACILITY = "FACILITY", "Right to manage a facility"


class RequestStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    REVISION_REQUIRED = "REVISION_REQUIRED", "Revision required"


class BusinessType(models.TextChoices):
    INDIVIDUAL = "INDIVIDUAL", "Individual"
    IE = "IE", "Individual entrepreneur"
    LLP = "LLP", "Limited liability partnership"


class DocumentKind(models.TextChoices):
    IDENTITY = "IDENTITY", "Identity document"
    BUSINESS_REGISTRATION = "BUSINESS_REGISTRATION", "Business registration"
    FACILITY_RIGHT = "FACILITY_RIGHT", "Ownership, lease or authorization"


class VerificationRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="verification_requests"
    )
    kind = models.CharField(max_length=9, choices=RequestKind)
    facility = models.ForeignKey(
        "facilities.Facility", null=True, blank=True, on_delete=models.PROTECT,
        related_name="verification_requests",
    )
    first_name = models.CharField(max_length=60, blank=True)
    last_name = models.CharField(max_length=60, blank=True)
    phone = models.CharField(max_length=16, blank=True)
    organization_name = models.CharField(max_length=120, blank=True)
    links = models.CharField(max_length=300, blank=True)
    business_type = models.CharField(max_length=10, choices=BusinessType, blank=True)
    business_id = models.CharField(max_length=12, blank=True)
    legal_address = models.CharField(max_length=200, blank=True)

    status = models.CharField(max_length=17, choices=RequestStatus, default=RequestStatus.PENDING)
    admin_comment = models.CharField(max_length=500, blank=True)
    # Bumped whenever what an administrator reviews changes, so a stale view cannot approve it.
    revision = models.PositiveIntegerField(default=0)
    consented_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ("-updated_at", "-id")
        indexes = [models.Index(fields=["status", "kind", "-updated_at"], name="verification_queue")]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "kind"], condition=Q(facility__isnull=True),
                name="one_verification_per_user_and_kind",
            ),
            models.UniqueConstraint(
                fields=["user", "facility"], condition=Q(facility__isnull=False),
                name="one_verification_per_user_and_facility",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind=RequestKind.FACILITY, facility__isnull=False)
                    | Q(kind__in=[RequestKind.ORGANIZER, RequestKind.OWNER], facility__isnull=True)
                ),
                name="verification_facility_matches_kind",
            ),
            models.CheckConstraint(
                condition=Q(status__in=RequestStatus.values), name="verification_status_valid"
            ),
        ]


class VerificationDocument(models.Model):
    """File bytes live encrypted in PostgreSQL: there is no URL or directory that serves them."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    request = models.ForeignKey(VerificationRequest, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=21, choices=DocumentKind)
    filename = models.CharField(max_length=120)
    content_type = models.CharField(max_length=20)
    size = models.PositiveIntegerField()
    encrypted_data = models.BinaryField()
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("uploaded_at", "id")
