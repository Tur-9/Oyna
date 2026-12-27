import re

from rest_framework import serializers

from apps.operations.models import AuditEntry
from config.errors import DomainError

from .models import BusinessType, DocumentKind, RequestKind, RequestStatus, VerificationRequest
from .services import AUDIT_ACTION, AUDIT_TARGET, missing_documents


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unexpected = data.keys() - self.fields.keys()
            if unexpected:
                raise serializers.ValidationError(
                    {field: ["This field is not allowed."] for field in unexpected}
                )
        return super().to_internal_value(data)


class PersonInput(StrictSerializer):
    first_name = serializers.CharField(max_length=60)
    last_name = serializers.CharField(max_length=60)
    phone = serializers.CharField(max_length=30)
    consent = serializers.BooleanField()

    def validate_phone(self, value):
        phone = re.sub(r"[\s()-]", "", value)
        if not re.fullmatch(r"\+?[0-9]{10,15}", phone):
            raise serializers.ValidationError("Enter a phone number with 10 to 15 digits.")
        return phone

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("Consent to personal data processing is required.")
        return value


class OrganizerInput(PersonInput):
    organization_name = serializers.CharField(max_length=120, allow_blank=True, default="")
    links = serializers.CharField(max_length=300, allow_blank=True, default="")


class OwnerInput(PersonInput):
    business_type = serializers.ChoiceField(BusinessType.values)
    organization_name = serializers.CharField(max_length=120, allow_blank=True, default="")
    business_id = serializers.CharField(max_length=12, allow_blank=True, default="")
    legal_address = serializers.CharField(max_length=200, allow_blank=True, default="")
    links = serializers.CharField(max_length=300, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["business_type"] == BusinessType.INDIVIDUAL:
            # Nothing about a business is collected from a private person.
            attrs.update(organization_name="", business_id="", legal_address="")
            return attrs
        errors = {
            name: ["This field is required for a business."]
            for name in ("organization_name", "business_id", "legal_address")
            if not attrs[name]
        }
        if attrs["business_id"] and not re.fullmatch(r"[0-9]{12}", attrs["business_id"]):
            errors["business_id"] = ["Enter the 12 digit BIN or IIN."]
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class FacilityClaimInput(StrictSerializer):
    facility_id = serializers.UUIDField()
    consent = serializers.BooleanField()

    validate_consent = PersonInput.validate_consent


INPUTS = {
    RequestKind.ORGANIZER: OrganizerInput,
    RequestKind.OWNER: OwnerInput,
    RequestKind.FACILITY: FacilityClaimInput,
}


def parse_application(kind, data):
    """Return (model fields, facility id) for one application."""
    if not isinstance(kind, str) or kind not in INPUTS:
        raise serializers.ValidationError({"kind": ["Choose a verification type."]})
    if not isinstance(data, dict):
        raise DomainError(400, "VALIDATION_ERROR", "Complete the verification form.")
    form = INPUTS[kind](data=data)
    form.is_valid(raise_exception=True)
    fields = dict(form.validated_data)
    fields.pop("consent")
    return fields, fields.pop("facility_id", None)


class DecisionInput(StrictSerializer):
    decision = serializers.ChoiceField(
        (RequestStatus.APPROVED, RequestStatus.REJECTED, RequestStatus.REVISION_REQUIRED)
    )
    reason = serializers.CharField(max_length=500, allow_blank=True, default="")
    revision = serializers.IntegerField(min_value=0)

    def validate(self, attrs):
        if attrs["decision"] != RequestStatus.APPROVED and not attrs["reason"]:
            raise serializers.ValidationError({"reason": ["Tell the applicant what is wrong."]})
        return attrs


class UploadInput(StrictSerializer):
    kind = serializers.ChoiceField(DocumentKind.values)
    file = serializers.FileField(use_url=False, max_length=255)


class RequestFilter(StrictSerializer):
    status = serializers.ChoiceField(RequestStatus.values, required=False)
    kind = serializers.ChoiceField(RequestKind.values, required=False)
    q = serializers.CharField(max_length=120, required=False, allow_blank=True)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


def request_data(request):
    facility = request.facility
    return {
        "id": str(request.pk),
        "kind": request.kind,
        "status": request.status,
        "revision": request.revision,
        "first_name": request.first_name,
        "last_name": request.last_name,
        "phone": request.phone,
        "organization_name": request.organization_name,
        "links": request.links,
        "business_type": request.business_type,
        "business_id": request.business_id,
        "legal_address": request.legal_address,
        "facility": facility and {"id": str(facility.pk), "name": facility.name, "address": facility.address},
        "admin_comment": request.admin_comment,
        "created_at": request.created_at,
        "updated_at": request.updated_at,
        "decided_at": request.decided_at,
        "documents": [
            {
                "id": str(document.pk), "kind": document.kind, "filename": document.filename,
                "size": document.size, "uploaded_at": document.uploaded_at,
            }
            for document in request.documents.all()
        ],
        "missing_documents": missing_documents(request),
    }


def admin_request_data(request):
    history = AuditEntry.objects.filter(
        action=AUDIT_ACTION, target_type=AUDIT_TARGET, target_id=request.pk
    ).select_related("actor")
    return request_data(request) | {
        "applicant": {
            "id": str(request.user_id), "display_name": request.user.display_name,
            "email": request.user.email,
        },
        "decided_by": request.decided_by and request.decided_by.display_name,
        "history": [
            {
                "previous": row.previous, "current": row.current, "reason": row.reason,
                "actor": row.actor.display_name, "created_at": row.created_at,
            }
            for row in history
        ],
    }


def request_rows():
    from django.db.models import Prefetch

    from .models import VerificationDocument

    return VerificationRequest.objects.select_related("user", "facility", "decided_by").prefetch_related(
        Prefetch("documents", queryset=VerificationDocument.objects.defer("encrypted_data"))
    )
