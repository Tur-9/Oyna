from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import OwnerStatus, Role, User
from apps.bookings.models import Booking
from apps.facilities.models import City, ClaimKind, Facility, Slot, SlotClaim, Sport, VerificationStatus
from apps.operations.models import AuditEntry, Notification
from apps.operations.reviews import eligible

from .models import RequestStatus, VerificationDocument, VerificationRequest
from .testing import PDF, pdf

API = "/api/v1"
MINE = f"{API}/verification/requests/"
ADMIN = f"{API}/admin/verification/"
PERSON = {"first_name": "Aru", "last_name": "Seitova", "phone": "+7 (701) 111-22-33", "consent": True}
COMPANY = PERSON | {
    "business_type": "LLP", "organization_name": "Arena TOO", "business_id": "123456789012",
    "legal_address": "Almaty, Abay 1",
}
PASSWORD = "River-Station!1824-Violet"


def client_for(user):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(user)
    return client


def send(client, method, path, data=None, multipart=False):
    token = client.get(f"{API}/auth/csrf/").json()["csrfToken"]
    return getattr(client, method)(
        path, data, format="multipart" if multipart else "json", HTTP_X_CSRFTOKEN=token
    )


class VerificationTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("applicant@example.test", display_name="Applicant")
        self.other = User.objects.create_user("intruder@example.test", display_name="Intruder")
        self.admin = User.objects.create_superuser("admin@example.test", PASSWORD, display_name="Admin")
        self.city = City.objects.create(slug="almaty", name="Almaty")
        self.sport = Sport.objects.create(slug="football", name="Football")
        self.client = client_for(self.user)
        self.intruder = client_for(self.other)
        self.reviewer = client_for(self.admin)

    def apply(self, kind="ORGANIZER", details=None, client=None):
        return send(client or self.client, "post", MINE, {"kind": kind, "details": details or PERSON})

    def upload(self, request_id, kind, file=None, client=None):
        return send(
            client or self.client, "post", f"{MINE}{request_id}/documents/",
            {"kind": kind, "file": file or pdf()}, multipart=True,
        )

    def revision(self, request_id):
        return VerificationRequest.objects.get(pk=request_id).revision

    def decide(self, request_id, decision, reason="", revision=None):
        body = {"decision": decision, "reason": reason}
        body["revision"] = self.revision(request_id) if revision is None else revision
        return send(self.reviewer, "post", f"{ADMIN}{request_id}/decision/", body)

    def approved_owner(self):
        row = self.apply("OWNER", COMPANY).json()
        self.upload(row["id"], "IDENTITY")
        self.upload(row["id"], "BUSINESS_REGISTRATION")
        self.assertEqual(self.decide(row["id"], "APPROVED").status_code, 200)
        self.user.refresh_from_db()
        return row

    def venue(self):
        venue = Facility.objects.create(
            owner=self.user, city=self.city, name="Court", address="Abay 1", hourly_price_kzt=5000
        )
        venue.sports.add(self.sport)
        return venue

    def test_organizer_submits_without_identity_documents_and_is_approved(self):
        response = self.apply()
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual((body["status"], body["phone"], body["missing_documents"]), ("PENDING", "+77011112233", []))
        self.user.refresh_from_db()
        self.assertEqual((self.user.role, self.user.organizer_status), (Role.PLAYER, "PENDING"))
        self.assertEqual(self.decide(body["id"], "APPROVED").status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.organizer_status, OwnerStatus.APPROVED)
        self.assertTrue(self.user.is_verified)
        self.assertEqual(Notification.objects.get(recipient=self.user).kind, "ORGANIZER_DECIDED")

    def test_invalid_applications_are_refused(self):
        for kind, details in (
            ("ORGANIZER", PERSON | {"consent": False}),
            ("ORGANIZER", PERSON | {"phone": "call me"}),
            ("ORGANIZER", PERSON | {"status": "APPROVED"}),
            ("OWNER", COMPANY | {"business_id": "123"}),
            ("OWNER", PERSON | {"business_type": "IE"}),
            ("ADMIN", PERSON),
        ):
            with self.subTest(kind=kind, details=details):
                self.assertEqual(self.apply(kind, details).status_code, 400)
        self.assertFalse(VerificationRequest.objects.exists())

    def test_private_owner_business_fields_are_not_stored(self):
        self.apply("OWNER", COMPANY | {"business_type": "INDIVIDUAL"})
        row = VerificationRequest.objects.get()
        self.assertEqual((row.business_id, row.legal_address, row.organization_name), ("", "", ""))

    def test_approval_requires_documents(self):
        row = self.apply("OWNER", COMPANY).json()
        self.assertEqual(row["missing_documents"], ["IDENTITY", "BUSINESS_REGISTRATION"])
        self.upload(row["id"], "IDENTITY")
        self.assertEqual(self.decide(row["id"], "APPROVED").json()["error"]["code"], "DOCUMENTS_REQUIRED")
        self.user.refresh_from_db()
        self.assertEqual(self.user.owner_status, OwnerStatus.PENDING)

    def test_rejection_shows_reason_and_allows_correction_and_resubmission(self):
        row = self.apply().json()
        self.assertEqual(self.decide(row["id"], "REJECTED").status_code, 400)
        self.assertEqual(self.decide(row["id"], "REJECTED", "Phone does not answer").status_code, 200)
        self.assertEqual(self.client.get(MINE).json()[0]["admin_comment"], "Phone does not answer")
        again = self.apply(details=PERSON | {"phone": "+77020000000"})
        self.assertEqual((again.json()["id"], again.json()["status"]), (row["id"], "PENDING"))
        self.assertEqual(self.decide(row["id"], "REVISION_REQUIRED", "Upload an ID").status_code, 200)
        self.assertEqual(self.upload(row["id"], "IDENTITY").status_code, 201)
        self.assertEqual(self.apply().status_code, 201)
        history = self.reviewer.get(f"{ADMIN}{row['id']}/").json()["history"]
        self.assertEqual(
            sorted((item["previous"], item["current"]) for item in history),
            sorted([
                ("", "PENDING"), ("PENDING", "REJECTED"), ("REJECTED", "PENDING"),
                ("PENDING", "REVISION_REQUIRED"), ("REVISION_REQUIRED", "PENDING"),
            ]),
        )

    def test_approved_application_is_locked(self):
        row = self.apply().json()
        self.decide(row["id"], "APPROVED")
        self.assertEqual(self.apply(details=PERSON | {"first_name": "Other"}).status_code, 409)
        self.assertEqual(self.upload(row["id"], "IDENTITY").status_code, 409)

    def test_other_users_cannot_reach_requests_or_documents(self):
        row = self.apply("OWNER", COMPANY).json()
        document = self.upload(row["id"], "IDENTITY").json()["documents"][0]["id"]
        path = f"{MINE}{row['id']}/documents/"
        self.assertEqual(self.intruder.get(MINE).json(), [])
        self.assertEqual(self.upload(row["id"], "IDENTITY", client=self.intruder).status_code, 404)
        self.assertEqual(send(self.intruder, "delete", f"{path}{document}/").status_code, 404)
        for client in (self.client, self.intruder):
            for url in (ADMIN, f"{ADMIN}{row['id']}/", f"{ADMIN}{row['id']}/documents/{document}/"):
                self.assertEqual(client.get(url).status_code, 403, url)
            self.assertEqual(
                send(client, "post", f"{ADMIN}{row['id']}/decision/", {"decision": "APPROVED"}).status_code, 403
            )
        self.assertEqual(APIClient().get(MINE).status_code, 401)
        self.assertEqual(VerificationDocument.objects.count(), 1)

    def test_admin_downloads_the_encrypted_document_and_access_is_logged(self):
        row = self.apply("OWNER", COMPANY).json()
        document = self.upload(row["id"], "IDENTITY", pdf("Удостоверение.pdf")).json()["documents"][0]
        stored = bytes(VerificationDocument.objects.get().encrypted_data)
        self.assertNotIn(b"%PDF", stored)
        response = self.reviewer.get(f"{ADMIN}{row['id']}/documents/{document['id']}/")
        self.assertEqual(response.content, PDF)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertTrue(AuditEntry.objects.filter(action="DOCUMENT_ACCESS", actor=self.admin).exists())
        self.assertEqual(send(self.reviewer, "delete", f"{ADMIN}{row['id']}/documents/{document['id']}/").status_code, 204)
        self.assertFalse(VerificationDocument.objects.exists())

    def test_upload_checks_type_size_content_and_count(self):
        row = self.apply("OWNER", COMPANY).json()
        for file in (
            SimpleUploadedFile("proof.exe", PDF),
            SimpleUploadedFile("proof.pdf", b"<script>alert(1)</script>"),
            SimpleUploadedFile("proof.png", PDF),
            pdf(data=b"%PDF-" + b"0" * (2 * 1024 * 1024) + b"%%EOF"),
        ):
            with self.subTest(name=file.name, size=file.size):
                self.assertEqual(self.upload(row["id"], "IDENTITY", file).status_code, 400)
        for _ in range(5):
            self.assertEqual(self.upload(row["id"], "IDENTITY").status_code, 201)
        self.assertEqual(self.upload(row["id"], "IDENTITY").json()["error"]["code"], "DOCUMENT_LIMIT")

    @override_settings(DOCUMENT_KEY="a-separate-document-key")
    def test_facility_right_is_verified_per_facility_and_reopened_when_the_venue_changes(self):
        self.approved_owner()
        venue = self.venue()
        claim = self.apply("FACILITY", {"facility_id": str(venue.pk), "consent": True}).json()
        legacy = f"{API}/admin/facilities/{venue.pk}/decision/"
        refused = send(self.reviewer, "post", legacy, {"decision": "APPROVED", "revision": self.revision(claim["id"])})
        self.assertEqual(refused.json()["error"]["code"], "DOCUMENTS_REQUIRED")
        self.upload(claim["id"], "FACILITY_RIGHT")
        self.assertEqual(self.decide(claim["id"], "APPROVED").status_code, 200)
        venue.refresh_from_db()
        self.assertEqual(venue.verification_status, VerificationStatus.APPROVED)
        self.assertEqual(Facility.objects.public().count(), 1)
        response = send(self.client, "patch", f"{API}/owner/facilities/{venue.pk}/", {"address": "Another street 2"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(VerificationRequest.objects.get(pk=claim["id"]).status, RequestStatus.REVISION_REQUIRED)
        self.assertEqual(Facility.objects.public().count(), 0)

    def test_facility_claim_requires_own_facility_and_an_owner_application(self):
        venue = self.venue()
        body = {"facility_id": str(venue.pk), "consent": True}
        self.assertEqual(self.apply("FACILITY", body).status_code, 403)
        self.apply("OWNER", PERSON | {"business_type": "INDIVIDUAL"}, client=self.intruder)
        self.assertEqual(self.apply("FACILITY", body, client=self.intruder).status_code, 404)

    def test_a_stale_review_cannot_approve_changed_data(self):
        self.approved_owner()
        venue = self.venue()
        claim = self.apply("FACILITY", {"facility_id": str(venue.pk), "consent": True}).json()
        self.upload(claim["id"], "FACILITY_RIGHT")
        seen = self.revision(claim["id"])
        send(self.client, "patch", f"{API}/owner/facilities/{venue.pk}/", {"name": "Another venue"})
        stale = self.decide(claim["id"], "APPROVED", revision=seen)
        self.assertEqual(stale.json()["error"]["code"], "APPLICATION_CHANGED")
        legacy = f"{API}/admin/facilities/{venue.pk}/decision/"
        for body in ({"decision": "APPROVED"}, {"decision": "APPROVED", "revision": seen}):
            self.assertEqual(send(self.reviewer, "post", legacy, body).status_code, 409)
        self.assertEqual(Facility.objects.public().count(), 0)
        self.assertEqual(self.decide(claim["id"], "APPROVED").status_code, 200)

    def test_owner_cannot_review_their_own_venue(self):
        venue = self.venue()
        ended = timezone.now() - timedelta(hours=2)
        times = {"starts_at": ended - timedelta(hours=1), "ends_at": ended}
        slot = Slot.objects.create(facility=venue, **times)
        claim = SlotClaim.objects.create(facility=venue, slot=slot, kind=ClaimKind.PRIVATE, **times)
        Booking.objects.create(claim=claim, player=self.user, total_price_kzt=1, venue_snapshot={})
        self.assertFalse(eligible(self.user.pk, timezone.now()).exists())

    def test_non_text_kind_and_demo_mode_are_refused(self):
        self.assertEqual(send(self.client, "post", MINE, {"kind": ["OWNER"], "details": PERSON}).status_code, 400)
        with override_settings(ISOLATED_DEMO=True):
            self.assertEqual(self.apply().status_code, 403)

    def test_queue_filters_by_status_and_type(self):
        self.apply()
        self.apply("OWNER", COMPANY, client=self.intruder)
        self.assertEqual(self.reviewer.get(ADMIN).json()["count"], 2)
        rows = self.reviewer.get(ADMIN, {"kind": "OWNER", "status": "PENDING"}).json()["results"]
        self.assertEqual([row["applicant"]["email"] for row in rows], [self.other.email])
        self.assertEqual(self.reviewer.get(ADMIN, {"status": "nope"}).status_code, 400)

    def test_registration_collects_the_application_and_keeps_private_fields_private(self):
        client = APIClient(enforce_csrf_checks=True)
        account = {"email": "new@example.test", "display_name": "New", "password": PASSWORD, "role": "OWNER"}
        register = f"{API}/auth/register/"
        self.assertEqual(send(client, "post", register, account).status_code, 400)
        self.assertFalse(User.objects.filter(email=account["email"]).exists())
        response = send(client, "post", register, account | {"verification": COMPANY})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["owner_status"], "PENDING")
        self.assertNotIn("123456789012", response.content.decode())
        self.assertEqual(VerificationRequest.objects.get(user__email=account["email"]).business_id, "123456789012")
