from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import OwnerStatus, Role, User
from apps.bookings.models import Booking
from apps.bookings.tests import cancellation, make_slot, reserve
from apps.facilities.models import Facility, VerificationStatus
from apps.facilities.test_sprint_2 import client_for, mutate

from . import halyk
from .models import CheckoutMode, Payment, PaymentState
from .services import reconcile, settle

URL = "/api/v1/booking-payments/"


@override_settings(
    HALYK_SANDBOX=True, HALYK_SHOP_ID="qa-shop", HALYK_TERMINAL_ID="qa-terminal",
    PAYMENT_RETURN_ORIGIN="https://qa.example.test",
)
class PaymentTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_almaty", stdout=StringIO())
        directory = Facility.objects.get(source_slug="kaysar-arena")
        owner = User.objects.create_user(
            "payment-owner@qa.example.test", role=Role.OWNER, owner_status=OwnerStatus.APPROVED,
        )
        venue = Facility.objects.create(
            owner=owner, city=directory.city, name=directory.name, address=directory.address,
            hourly_price_kzt=1500, verification_status=VerificationStatus.APPROVED,
        )
        venue.sports.set(directory.sports.all())
        cls.slot = make_slot(venue)
        cls.player = User.objects.create_user("payment-player@qa.example.test")
        cls.other = User.objects.create_user("payment-other@qa.example.test")

    def start(self, client, key="halyk-booking"):
        return mutate(client, "post", URL, {"slot_id": str(self.slot.pk), "expected_total_price_kzt": 1500}, key)

    def test_checkout_holds_slot_and_only_verified_charge_creates_booking_and_refunds(self):
        player, other = client_for(self.player), client_for(self.other)
        self.assertEqual(self.start(player).status_code, 201)
        row = Payment.objects.get()
        self.assertEqual(self.start(player).json()["id"], str(row.pk))
        self.assertEqual(other.get(f"{URL}{row.pk}/").status_code, 404)
        self.assertEqual(reserve(other, self.slot).status_code, 409)
        self.assertEqual(Booking.objects.count(), 0)
        with (
            patch("apps.payments.halyk.get_token", return_value="qa-token"),
            patch("apps.payments.halyk.create_invoice", return_value=("qa-link", "https://test-epay.epayment.kz/checkout")),
        ):
            self.assertEqual(mutate(player, "post", f"{URL}{row.pk}/launch/", {}).status_code, 200)
        reference = uuid4()
        with (
            patch("apps.payments.halyk.get_token", return_value="qa-token"),
            patch("apps.payments.halyk.verify", return_value=("CHARGE", reference)),
        ):
            reconcile(row.pk)
            reconcile(row.pk)
        row.refresh_from_db()
        self.assertEqual((row.state, Booking.objects.count()), (PaymentState.PAID, 1))
        self.assertEqual(cancellation(player, row.booking_id).status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.REFUND_PENDING)
        with (
            patch("apps.payments.halyk.get_token", return_value="qa-token"),
            patch("apps.payments.halyk.verify", side_effect=[("CHARGE", reference), ("REFUND", reference)]),
            patch("apps.payments.halyk.operate") as operation,
        ):
            reconcile(row.pk)
        operation.assert_called_once_with(reference, "refund", "qa-token")
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.REFUNDED)

    def test_expiry_waits_for_link_deactivation_and_pending_payment_reconciliation(self):
        client = client_for(self.player)
        self.start(client)
        row = Payment.objects.get()
        row.held_until = timezone.now() - timedelta(minutes=1)
        row.invoice_link_id = "qa-link"
        row.save(update_fields=["held_until", "invoice_link_id"])
        settle(row.pk, "NOT_FOUND", None)
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.PENDING)
        self.assertIsNone(row.claim.released_at)
        row.link_closed_at = timezone.now() - timedelta(minutes=21)
        row.save(update_fields=["link_closed_at"])
        settle(row.pk, "NOT_FOUND", None)
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.FAILED)
        self.assertIsNotNone(row.claim.released_at)
        self.assertEqual(reserve(client_for(self.other), self.slot).status_code, 201)

    def test_provider_rejects_mismatched_invoice_and_amount(self):
        client = client_for(self.player)
        self.start(client)
        payment = Payment.objects.get()
        response = {
            "resultCode": "100", "transaction": {
                "id": str(uuid4()), "invoiceID": payment.invoice_id, "currency": "KZT",
                "terminal": "qa-terminal", "statusName": "CHARGE", "reasonCode": "0",
                "amount": 1500, "orgAmount": 1500,
            },
        }
        with patch("apps.payments.halyk.request_json", return_value=response):
            self.assertEqual(halyk.verify(payment, "qa-token")[0], "CHARGE")
            for key, value in {"invoiceID": "different", "amount": 1499, "currency": "USD", "terminal": "elsewhere"}.items():
                with self.subTest(key=key), patch.dict(response["transaction"], {key: value}):
                    with self.assertRaises(halyk.ProviderError):
                        halyk.verify(payment, "qa-token")
        self.assertFalse(Booking.objects.exists())

    def test_natural_bank_expiry_still_requires_authoritative_unpaid_status(self):
        self.start(client_for(self.player))
        row = Payment.objects.get()
        row.held_until = timezone.now() - timedelta(days=1)
        row.link_opened_at = timezone.now() - timedelta(days=1, minutes=21)
        row.invoice_link_id = "unclosed-qa-link"
        row.save(update_fields=["held_until", "link_opened_at", "invoice_link_id"])
        settle(row.pk, "NEW", None)
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.PENDING)
        self.assertIsNone(row.claim.released_at)
        settle(row.pk, "NOT_FOUND", None)
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.FAILED)
        self.assertIsNotNone(row.claim.released_at)

    @override_settings(HALYK_CHECKOUT_MODE=CheckoutMode.WIDGET, HALYK_WIDGET_TERMINAL_ID="retail-terminal")
    def test_widget_uses_private_scoped_launch_and_reconciles_through_retail_terminal(self):
        player = client_for(self.player)
        other = client_for(self.other)
        self.assertEqual(self.start(player).status_code, 201)
        row = Payment.objects.get()
        root = f"{URL}{row.pk}/"
        self.assertEqual(row.checkout_mode, CheckoutMode.WIDGET)
        self.assertEqual(mutate(other, "post", root + "launch/", {}).status_code, 404)
        parameters = {"invoiceId": row.invoice_id, "auth": {"access_token": "local-widget-test"}}
        with patch("apps.payments.halyk.open_widget", return_value=(parameters, 1200)):
            response = mutate(player, "post", root + "launch/", {})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["widget"], parameters)
        self.assertNotIn("widget", player.get(root).json())
        self.assertEqual(Booking.objects.count(), 0)
        reference = uuid4()
        with (
            patch("apps.payments.halyk.get_widget_status_token", return_value="server-only"),
            patch("apps.payments.halyk.verify", return_value=("CHARGE", reference)) as verify,
        ):
            reconcile(row.pk)
        verify.assert_called_once_with(row, "server-only")
        row.refresh_from_db()
        self.assertEqual((row.state, Booking.objects.count()), (PaymentState.PAID, 1))

    @override_settings(HALYK_CHECKOUT_MODE=CheckoutMode.WIDGET)
    def test_an_issued_widget_needs_terminal_status_even_after_its_token_expires(self):
        player = client_for(self.player)
        self.assertEqual(self.start(player).status_code, 201)
        row = Payment.objects.get()
        row.held_until = timezone.now() - timedelta(minutes=1)
        row.widget_expires_at = timezone.now() - timedelta(hours=1)
        row.save(update_fields=["held_until", "widget_expires_at"])
        settle(row.pk, "NOT_FOUND", None)
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.REVIEW)
        self.assertIsNone(row.claim.released_at)
        settle(row.pk, "CANCEL", uuid4())
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.FAILED)
        self.assertIsNotNone(row.claim.released_at)

    @override_settings(HALYK_CHECKOUT_MODE=CheckoutMode.WIDGET)
    def test_an_expired_widget_that_was_never_issued_releases_without_calling_bank(self):
        self.assertEqual(self.start(client_for(self.player)).status_code, 201)
        row = Payment.objects.get()
        Payment.objects.filter(pk=row.pk).update(held_until=timezone.now() - timedelta(seconds=1))
        with patch("apps.payments.halyk.get_widget_status_token") as token:
            reconcile(row.pk)
        token.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.state, PaymentState.FAILED)
        self.assertIsNotNone(row.claim.released_at)
