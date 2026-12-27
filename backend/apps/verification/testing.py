"""Shared helpers for tests that need an application with its documents."""

from django.core.files.uploadedfile import SimpleUploadedFile

from .models import DocumentKind, RequestKind
from .services import add_document, submit

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def pdf(name="proof.pdf", data=PDF):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


def apply_as_owner(user):
    request = submit(user.pk, RequestKind.OWNER, {
        "first_name": "Aru", "last_name": "Test", "phone": "+77000000000", "business_type": "INDIVIDUAL",
    })
    add_document(user.pk, request.pk, DocumentKind.IDENTITY, pdf())
    return request


def claim_facility(user, facility_id):
    request = submit(user.pk, RequestKind.FACILITY, {}, facility_id=facility_id)
    add_document(user.pk, request.pk, DocumentKind.FACILITY_RIGHT, pdf())
    return request
