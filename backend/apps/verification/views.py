from cryptography.fernet import InvalidToken
from django.conf import settings
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.accounts.security import enforce_account_limit
from apps.accounts.views import AccountView
from apps.facilities.management_api import AdminView, parsed
from apps.operations.admin_api import paginated
from apps.operations.notifications import audit
from config.errors import DomainError

from . import services
from .documents import ALLOWED, decrypt
from .models import VerificationDocument, VerificationRequest
from .serializers import (
    DecisionInput,
    RequestFilter,
    UploadInput,
    admin_request_data,
    parse_application,
    request_data,
    request_rows,
)


def own(request, pk):
    return get_object_or_404(request_rows(), pk=pk, user_id=request.user.pk)


def refuse_demo():
    # Demo logins are shared, so nothing personal may be stored under them.
    if settings.ISOLATED_DEMO:
        raise DomainError(403, "FORBIDDEN", "Verification is disabled in the public demonstration.")


class MyRequests(AccountView):
    def get(self, request):
        return Response([request_data(row) for row in request_rows().filter(user_id=request.user.pk)])

    def post(self, request):
        """Body: {"kind": ..., "details": {...}}. Posting again corrects and resubmits."""
        refuse_demo()
        enforce_account_limit(request.user.pk, "verification-submit", 20)
        kind = request.data.get("kind") if isinstance(request.data, dict) else None
        fields, facility_id = parse_application(kind, request.data.get("details") if kind else None)
        row = services.submit(request.user.pk, kind, fields, facility_id=facility_id)
        return Response(request_data(own(request, row.pk)), status=201)


class MyDocuments(AccountView):
    parser_classes = [MultiPartParser]

    def post(self, request, pk):
        refuse_demo()
        enforce_account_limit(request.user.pk, "verification-upload", 30)
        data = parsed(UploadInput, request.data)
        services.add_document(request.user.pk, pk, data["kind"], data["file"])
        return Response(request_data(own(request, pk)), status=201)


class MyDocument(AccountView):
    def delete(self, request, pk, document):
        services.delete_document(request.user.pk, pk, document)
        return Response(status=204)


class AdminRequests(AdminView):
    def get(self, request):
        filters = parsed(RequestFilter, request.query_params.dict())
        rows = request_rows()
        for key in ("status", "kind"):
            if value := filters.get(key):
                rows = rows.filter(**{key: value})
        if term := filters.get("q"):
            rows = rows.filter(Q(user__email__icontains=term) | Q(user__display_name__icontains=term))
        return paginated(request, rows, admin_request_data)


class AdminRequest(AdminView):
    def get(self, request, pk):
        return Response(admin_request_data(get_object_or_404(request_rows(), pk=pk)))


class AdminDecision(AdminView):
    def post(self, request, pk):
        data = parsed(DecisionInput, request.data)
        services.decide(request.user, pk, data["decision"], data["reason"], data["revision"])
        return Response(admin_request_data(get_object_or_404(request_rows(), pk=pk)))


class AdminDocument(AdminView):
    """The only route that returns document bytes."""

    def get(self, request, pk, document):
        row = get_object_or_404(VerificationDocument, pk=document, request_id=pk)
        audit(request.user, "DOCUMENT_ACCESS", "verification", row.request_id, "", "", f"Opened {row.kind}.")
        extension = next(key for key, rule in ALLOWED.items() if rule[0] == row.content_type)
        try:
            data = decrypt(row.encrypted_data)
        except InvalidToken as exc:
            raise DomainError(409, "DOCUMENT_UNREADABLE", "The document key changed. Ask for a new upload.") from exc
        response = HttpResponse(data, content_type=row.content_type)
        response["Content-Disposition"] = f'attachment; filename="{row.kind.lower()}-{row.pk}{extension}"'
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "sandbox; default-src 'none'"
        return response

    def delete(self, request, pk, document):
        ref = get_object_or_404(VerificationRequest, pk=pk)
        row = get_object_or_404(VerificationDocument.objects.defer("encrypted_data"), pk=document, request=ref)
        audit(request.user, "DOCUMENT_DELETE", "verification", ref.pk, "", "", f"Deleted {row.kind}.")
        row.delete()
        return Response(status=204)
