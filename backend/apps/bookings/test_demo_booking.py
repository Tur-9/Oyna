from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import OwnerStatus, Role, User
from apps.facilities.models import City, Facility, FacilitySport, Slot, SlotClaim, Sport, VerificationStatus
from apps.facilities.schedule import ALMATY, local_today
from apps.payments.models import DemoCheckout, PaymentAttempt
from apps.tournaments.models import Tournament

from .models import Booking

API = "/api/v1/"


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def account(name, **extra):
    return User.objects.create_user(f"{name}@example.test", "long-test-password-1", display_name=name, **extra)


def tomorrow(days=1):
    return local_today() + timedelta(days=days)


def at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), ALMATY).isoformat()


def post(client, path, body, key=None):
    return client.post(API + path, body, format="json", headers={"Idempotency-Key": key or uuid4().hex})


@override_settings(DEMO_BOOKING=True)
class DemoBookingTests(TransactionTestCase):
    def setUp(self):
        self.city, _ = City.objects.get_or_create(slug="almaty", defaults={"name": "Almaty"})
        self.sport, _ = Sport.objects.get_or_create(slug="football", defaults={"name": "Football"})
        # A directory listing: real venue, no operator on Oyna, no published price or hours.
        self.listing = Facility.objects.create(
            city=self.city, name="Listed pitch", address="Street 1", source_slug="listed",
            source_url="https://example.test/", opens_at=None, closes_at=None, hourly_price_kzt=None,
            verification_status=VerificationStatus.APPROVED,
        )
        FacilitySport.objects.create(facility=self.listing, sport=self.sport)
        self.owner = account("owner", role=Role.OWNER, owner_status=OwnerStatus.APPROVED)
        self.player = account("player")
        self.other = account("second")

    def calendar(self, venue, day=None, client=None):
        day = day or tomorrow()
        response = (client or APIClient()).get(f"{API}facilities/{venue.pk}/availability/", {"date": day})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["slots"]

    def checkout(self, user, slot_id, key=None):
        return post(client_for(user), "demo-checkouts/", {"slot_id": slot_id}, key)

    def pay(self, user, checkout_id, outcome="success", key=None):
        body = {"method": "DEMO_CARD", "outcome": outcome}
        return post(client_for(user), f"demo-checkouts/{checkout_id}/pay/", body, key)

    def owner_venue(self, **extra):
        body = {
            "name": "Own pitch", "address": "Street 2", "city_id": self.city.pk,
            "sport_ids": [self.sport.pk], "hourly_price_kzt": 8000, "opens_at": "10:00",
            "closes_at": "14:00", "auto_schedule": True, **extra,
        }
        response = client_for(self.owner).post(API + "owner/facilities/", body, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        return Facility.objects.get(pk=response.json()["id"])

    def manual(self, venue, start, end, client=None, **extra):
        body = {
            "starts_at": at(tomorrow(), *start), "ends_at": at(tomorrow(), *end), "customer_name": "Walk in",
            "price_kzt": 5000, "source": "OFFLINE", **extra,
        }
        return post(client or client_for(self.owner), f"owner/facilities/{venue.pk}/manual-bookings/", body)

    def test_owner_cannot_book_own_venue(self):
        venue = self.owner_venue()
        slot = self.calendar(venue)[0]
        refused = self.checkout(self.owner, slot["id"])
        self.assertEqual((refused.status_code, refused.json()["error"]["code"]), (403, "OWN_VENUE"))
        self.assertEqual(SlotClaim.objects.count(), 0)
        # Offline bookings and other people's venues are unaffected.
        self.assertEqual(self.manual(venue, (10, 0), (11, 0)).status_code, 201)
        listed = self.calendar(self.listing)[0]
        self.assertEqual(self.checkout(self.owner, listed["id"]).status_code, 201)

    def test_listing_gets_slots_with_demo_price_and_hours(self):
        slots = self.calendar(self.listing)
        self.assertEqual(len(slots), 13)
        self.assertEqual({slot["total_price_kzt"] for slot in slots}, {10000})
        self.assertEqual(len(self.calendar(self.listing)), 13)
        detail = APIClient().get(f"{API}facilities/{self.listing.pk}/").json()
        self.assertTrue(detail["online_booking"] and detail["demo_booking"] and detail["demo_price"])
        self.assertEqual((detail["opens_at"], detail["closes_at"]), ("09:00", "22:00"))

    def test_hold_pay_confirm_and_others_see_it(self):
        slot = self.calendar(self.listing)[0]
        held = self.checkout(self.player, slot["id"])
        self.assertEqual((held.status_code, held.json()["state"]), (201, "HELD"))
        self.assertEqual(self.calendar(self.listing)[0]["availability"], "PAYMENT_HOLD")
        # A held time is not a booking until it is paid for.
        self.assertEqual(client_for(self.player).get(API + "bookings/?period=upcoming").json()["count"], 0)
        self.assertFalse(Booking.objects.exists())
        self.assertEqual(self.checkout(self.other, slot["id"]).status_code, 409)
        self.assertEqual(self.pay(self.other, held.json()["id"]).status_code, 404)
        paid = self.pay(self.player, held.json()["id"], key="pay-1")
        self.assertEqual(paid.json()["state"], "PAID")
        self.assertEqual(self.pay(self.player, held.json()["id"], key="pay-1").json()["state"], "PAID")
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        self.assertTrue(Booking.objects.get().is_demo)
        self.assertEqual(self.calendar(self.listing)[0]["availability"], "BOOKED")

    def test_several_hours_are_one_booking(self):
        slots = self.calendar(self.listing)
        body = {"slot_id": slots[0]["id"], "slot_count": 3, "expected_total_price_kzt": 30000}
        held = post(client_for(self.player), "demo-checkouts/", body)
        self.assertEqual(held.status_code, 201, held.content)
        self.assertEqual(held.json()["amount_kzt"], 30000)
        self.assertEqual(held.json()["ends_at"], slots[2]["ends_at"])
        states = [slot["availability"] for slot in self.calendar(self.listing)[:4]]
        self.assertEqual(states, ["PAYMENT_HOLD"] * 3 + ["AVAILABLE"])
        # Any range that touches a taken hour is refused.
        overlap = {"slot_id": slots[2]["id"], "slot_count": 2}
        self.assertEqual(post(client_for(self.other), "demo-checkouts/", overlap).status_code, 409)
        self.assertEqual(self.pay(self.player, held.json()["id"]).json()["state"], "PAID")
        self.assertEqual(Booking.objects.get().claim.ends_at.isoformat()[:16], slots[2]["ends_at"][:16])
        # The range cannot run past the last hour of the day.
        late = {"slot_id": slots[-1]["id"], "slot_count": 2}
        self.assertEqual(post(client_for(self.other), "demo-checkouts/", late).status_code, 409)

    def test_failed_payment_releases_the_slot_and_is_stored(self):
        slot = self.calendar(self.listing)[0]
        held = self.checkout(self.player, slot["id"]).json()
        failed = self.pay(self.player, held["id"], "failure").json()
        self.assertEqual((failed["state"], failed["attempts"][0]["status"]), ("FAILED", "FAILED"))
        self.assertFalse(Booking.objects.exists())
        self.assertEqual(self.pay(self.player, held["id"]).status_code, 409)
        self.assertEqual(self.checkout(self.other, slot["id"]).status_code, 201)

    def test_expired_hold_cannot_be_paid_and_frees_the_slot(self):
        slot = self.calendar(self.listing)[0]
        held = self.checkout(self.player, slot["id"]).json()
        DemoCheckout.objects.update(expires_at=timezone.now())
        self.assertEqual(self.calendar(self.listing)[0]["availability"], "AVAILABLE")
        self.assertEqual(self.pay(self.player, held["id"]).status_code, 409)
        self.assertFalse(Booking.objects.exists())

    def test_any_user_account_books_but_admin_does_not(self):
        slots = self.calendar(self.listing)
        self.assertEqual(self.checkout(self.owner, slots[0]["id"]).status_code, 201)
        admin = User.objects.create_superuser("admin@example.test", "long-test-password-1", display_name="a")
        self.assertEqual(self.checkout(admin, slots[1]["id"]).status_code, 403)
        direct = post(client_for(self.player), "bookings/", {"slot_id": slots[2]["id"]})
        self.assertEqual(direct.json()["error"]["code"], "PAYMENT_REQUIRED")

    def test_hold_limit(self):
        slots = self.calendar(self.listing)
        for slot in slots[:3]:
            self.assertEqual(self.checkout(self.player, slot["id"]).status_code, 201)
        self.assertEqual(self.checkout(self.player, slots[3]["id"]).json()["error"]["code"], "TOO_MANY_HOLDS")

    def test_cancel_paid_booking_frees_slot_and_keeps_history(self):
        slot = self.calendar(self.listing, tomorrow(2))[0]
        held = self.checkout(self.player, slot["id"]).json()
        booking = self.pay(self.player, held["id"]).json()["booking_id"]
        cancelled = post(client_for(self.player), f"bookings/{booking}/cancel/", {})
        self.assertEqual(cancelled.json()["status"], "CANCELLED")
        self.assertEqual(DemoCheckout.objects.get().state, "REFUNDED")
        self.assertEqual(self.calendar(self.listing, tomorrow(2))[0]["availability"], "AVAILABLE")

    def test_concurrent_checkouts_give_one_winner(self):
        slot = self.calendar(self.listing)[0]
        barrier = Barrier(2)

        def attempt(user):
            client = client_for(user)
            barrier.wait()
            try:
                return post(client, "demo-checkouts/", {"slot_id": slot["id"]}).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, [self.player, self.other])), [201, 409])
        self.assertEqual(SlotClaim.objects.filter(released_at__isnull=True).count(), 1)

    def test_new_owner_venue_is_live_and_follows_its_settings(self):
        venue = self.owner_venue(surface="ARTIFICIAL", game_formats=["5v5"], has_parking=True)
        self.assertEqual(venue.verification_status, "APPROVED")
        self.assertEqual(APIClient().get(API + "facilities/", {"q": "Own"}).json()["count"], 1)
        self.assertEqual(len(self.calendar(venue)), 4)
        owner = client_for(self.owner)
        url = f"{API}owner/facilities/{venue.pk}/"
        self.assertEqual(owner.patch(url, {"closes_at": "12:00"}, format="json").status_code, 200)
        self.assertEqual(len(self.calendar(venue)), 2)
        owner.patch(url, {"closed_dates": [str(tomorrow())]}, format="json")
        self.assertEqual(self.calendar(venue), [])
        owner.patch(url, {"closed_dates": [], "slot_minutes": 120}, format="json")
        self.assertEqual(len(self.calendar(venue)), 1)
        owner.patch(url, {"bookings_enabled": False}, format="json")
        self.assertEqual(self.calendar(venue), [])
        owner.patch(url, {"is_active": False}, format="json")
        self.assertEqual(APIClient().get(f"{API}facilities/{venue.pk}/").status_code, 404)

    def test_settings_change_keeps_booked_slots(self):
        venue = self.owner_venue()
        slot = self.calendar(venue)[0]
        held = self.checkout(self.player, slot["id"]).json()
        self.pay(self.player, held["id"])
        client_for(self.owner).patch(
            f"{API}owner/facilities/{venue.pk}/", {"slot_minutes": 90}, format="json"
        )
        slots = self.calendar(venue)
        self.assertEqual(slots[0]["availability"], "BOOKED")
        # 10:00-11:00 stays, so 90 minute slots start from the next free step.
        self.assertEqual([s["duration_minutes"] for s in slots], [60, 90])

    def test_manual_booking_blocks_overlaps_and_can_be_moved_and_cancelled(self):
        venue = self.owner_venue()
        self.calendar(venue)
        created = self.manual(venue, (10, 30), (11, 30), customer_phone="+7 700 000 00 00")
        self.assertEqual(created.status_code, 201, created.content)
        states = [slot["availability"] for slot in self.calendar(venue)]
        self.assertEqual(states, ["BOOKED", "BOOKED", "AVAILABLE", "AVAILABLE"])
        self.assertEqual(self.manual(venue, (11, 0), (12, 0)).status_code, 409)
        self.assertNotIn("Walk in", str(self.calendar(venue)))
        owner = client_for(self.owner)
        url = f"{API}owner/bookings/{created.json()['id']}/"
        moved = owner.patch(url, {"starts_at": at(tomorrow(), 12), "ends_at": at(tomorrow(), 13)}, format="json")
        self.assertEqual(moved.status_code, 200, moved.content)
        states = [slot["availability"] for slot in self.calendar(venue)]
        self.assertEqual(states, ["AVAILABLE", "AVAILABLE", "BOOKED", "AVAILABLE"])
        self.assertEqual(post(owner, url.removeprefix(API) + "cancel/", {}).json()["status"], "CANCELLED")
        self.assertEqual({s["availability"] for s in self.calendar(venue)}, {"AVAILABLE"})
        self.assertEqual(Booking.objects.count(), 1)

    def test_manual_booking_cannot_overlap_a_held_slot(self):
        venue = self.owner_venue()
        self.checkout(self.player, self.calendar(venue)[0]["id"])
        self.assertEqual(self.manual(venue, (10, 0), (11, 0)).status_code, 409)

    def test_owner_cancels_customer_booking_but_cannot_move_it(self):
        venue = self.owner_venue()
        held = self.checkout(self.player, self.calendar(venue)[0]["id"]).json()
        booking = self.pay(self.player, held["id"]).json()["booking_id"]
        owner = client_for(self.owner)
        url = f"owner/bookings/{booking}/"
        self.assertEqual(owner.patch(API + url, {"comment": "x"}, format="json").status_code, 409)
        self.assertEqual(post(owner, url + "cancel/", {}).status_code, 200)
        history = client_for(self.player).get(API + "bookings/", {"period": "cancelled"}).json()
        self.assertEqual(history["count"], 1)
        self.assertNotIn("customer_phone", history["results"][0])

    def test_other_owners_cannot_touch_a_venue_or_its_bookings(self):
        venue = self.owner_venue()
        booking = self.manual(venue, (10, 0), (11, 0)).json()["id"]
        stranger = client_for(account("stranger", role=Role.OWNER, owner_status=OwnerStatus.APPROVED))
        base = f"{API}owner/facilities/{venue.pk}/"
        self.assertEqual(stranger.patch(base, {"name": "x"}, format="json").status_code, 404)
        self.assertEqual(self.manual(venue, (12, 0), (13, 0), client=stranger).status_code, 404)
        self.assertEqual(post(stranger, f"owner/bookings/{booking}/cancel/", {}).status_code, 404)
        self.assertEqual(stranger.patch(f"{API}owner/bookings/{booking}/", {}, format="json").status_code, 404)
        upload = {"file": SimpleUploadedFile("a.png", b"\x89PNG\r\n\x1a\nIEND")}
        self.assertEqual(stranger.post(base + "photos/", upload, format="multipart").status_code, 404)
        self.assertEqual(client_for(self.player).get(API + "owner/stats/").status_code, 403)

    def test_statistics_separate_sources_and_demo_amounts(self):
        venue = self.owner_venue()
        slots = self.calendar(venue)
        held = self.checkout(self.player, slots[0]["id"]).json()
        self.pay(self.player, held["id"])
        self.manual(venue, (11, 0), (12, 0))
        self.manual(venue, (12, 0), (13, 0), source="ONLINE", price_kzt=3000)
        data = client_for(self.owner).get(API + "owner/stats/").json()
        self.assertEqual((data["facilities_total"], data["upcoming"], data["value"]), (1, 3, 16000))
        self.assertEqual(data["online"], {"count": 1, "value": 8000})
        self.assertEqual(data["manual_offline"], {"count": 1, "value": 5000})
        self.assertEqual(data["manual_online"], {"count": 1, "value": 3000})
        self.assertEqual(data["demo"], {"count": 1, "value": 8000})
        listed = client_for(self.owner).get(API + "owner/facilities/").json()[0]
        self.assertEqual(listed["upcoming_bookings"], 3)

    def test_settings_change_survives_a_pending_tournament_request(self):
        venue = self.owner_venue()
        self.calendar(venue)
        slot = Slot.objects.filter(facility=venue).order_by("starts_at").first()
        Tournament.objects.create(
            organizer=self.player, facility=venue, sport=self.sport, starts_at=slot.starts_at,
            ends_at=slot.ends_at, name="Cup", capacity=8,
        )
        url = f"{API}owner/facilities/{venue.pk}/"
        changed = client_for(self.owner).patch(url, {"bookings_enabled": False}, format="json")
        self.assertEqual(changed.status_code, 200, changed.content)
        self.assertFalse(Slot.objects.filter(pk=slot.pk, is_published=True).exists())

    def test_photo_upload_checks_content_and_can_be_deleted(self):
        venue = self.owner_venue()
        owner = client_for(self.owner)
        url = f"{API}owner/facilities/{venue.pk}/photos/"
        bad = owner.post(url, {"file": SimpleUploadedFile("a.png", b"<svg/>")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        data = b"\x89PNG\r\n\x1a\nxxxxIEND"
        fake = SimpleUploadedFile("a.webp", b"RIFF0000WEBP<html>")
        self.assertEqual(owner.post(url, {"file": fake}, format="multipart").status_code, 400)
        good = owner.post(url, {"file": SimpleUploadedFile("a.png", data)}, format="multipart")
        self.assertEqual(good.status_code, 201, good.content)
        photo = good.json()["images"][0]
        self.assertEqual(APIClient().get(photo["url"]).content, data)
        self.assertEqual(owner.delete(f"{url}{photo['id']}/").json()["images"], [])
        self.assertEqual(APIClient().get(photo["url"]).status_code, 404)


class DemoOffTests(TransactionTestCase):
    def test_demo_checkout_is_off_by_default(self):
        player = account("player")
        response = post(client_for(player), "demo-checkouts/", {"slot_id": str(uuid4())})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(Slot.objects.exists())


@override_settings(DEMO_BOOKING=True)
class DemoReviewTests(DemoBookingTests.__base__):
    def test_finished_demo_booking_can_be_reviewed_as_a_demo_review(self):
        DemoBookingTests.setUp(self)
        slot = DemoBookingTests.calendar(self, self.listing)[0]
        held = DemoBookingTests.checkout(self, self.player, slot["id"]).json()
        DemoBookingTests.pay(self, self.player, held["id"])
        booking = Booking.objects.get()
        client = client_for(self.player)
        body = {"booking_id": str(booking.pk), "rating": 4}
        self.assertEqual(post(client, "reviews/", body).status_code, 404)

        later = timezone.now() + timedelta(days=3)
        with patch("apps.operations.reviews.timezone.now", return_value=later):
            with override_settings(DEMO_BOOKING=False):
                self.assertEqual(post(client, "reviews/", body).status_code, 404)
            created = post(client, "reviews/", body)
        self.assertEqual(created.status_code, 201, created.content)
        self.assertTrue(created.json()["is_sample"])

        # A directory listing has no operator, yet its demo reviews are public.
        listed = client.get(f"{API}facilities/{self.listing.pk}/reviews/").json()
        self.assertEqual(listed["summary"]["count"], 1)
