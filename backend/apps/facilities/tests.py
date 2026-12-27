from io import StringIO
from os import environ
from unittest.mock import patch
from uuid import UUID

from django.core.cache import caches
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import OwnerStatus, Role, User
from apps.bookings.tests import make_slot, reserve

from .management.commands.retire_sample_venues import SPRINT6_VENUES
from .models import City, Facility, FacilityPhoto, Sport, VerificationStatus
from .schedule import local_today
from .test_sprint_2 import client_for

CATALOG = "/api/v1/facilities/"


def seed():
    with (
        override_settings(DEV_MODE=True, DEV_SEED=True),
        patch.dict(environ, OYNA_DEMO_PASSWORD="Fixture!Pass-9934"),
    ):
        call_command("seed_demo", stdout=StringIO())


@override_settings(SHOW_SAMPLE_FACILITIES=True)
class CatalogTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        seed()
        cls.owner = User.objects.get(role=Role.OWNER)
        cls.city = City.objects.get()
        cls.sport = Sport.objects.get()

    def facility(self, **overrides):
        fields = {
            "owner": self.owner,
            "city": self.city,
            "name": "Fixture",
            "address": "Fixture address",
            "hourly_price_kzt": 5000,
            "verification_status": VerificationStatus.APPROVED,
        }
        facility = Facility.objects.create(**(fields | overrides))
        facility.sports.add(self.sport)
        return facility

    def test_a04_catalog_hides_ineligible_facilities_and_owner_data(self):
        self.facility(is_active=False)
        self.facility(verification_status=VerificationStatus.PENDING)
        for status, active in (
            (OwnerStatus.PENDING, True),
            (OwnerStatus.REJECTED, True),
            (OwnerStatus.APPROVED, False),
        ):
            owner = User.objects.create_user(
                f"{status.lower()}@example.test",
                role=Role.OWNER,
                owner_status=status,
                is_active=active,
            )
            self.facility(owner=owner)
        self.facility().sports.clear()
        self.facility(owner=User.objects.get(role=Role.PLAYER))
        response = self.client.get(CATALOG)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["count"], 20)
        self.assertEqual(len(body["results"]), 20)
        self.assertTrue(all(venue["is_sample"] for venue in body["results"]))
        first = body["results"][0]
        self.assertEqual(first["name"], "Arena 01")
        self.assertEqual(first["hourly_price_kzt"], 12000)
        self.assertEqual(first["city"], {"slug": "almaty", "name": "Almaty"})
        self.assertEqual(first["sports"], [{"slug": "football", "name": "Football"}])
        self.assertNotIn("owner", first)
        self.assertNotIn(self.owner.email, response.content.decode())

    def test_a05_no_visible_facilities(self):
        Facility.objects.update(is_active=False)
        self.facility(verification_status=VerificationStatus.REJECTED)
        self.assertEqual(
            self.client.get(CATALOG).json(), {"count": 0, "next": None, "previous": None, "results": []}
        )

    def test_almaty_import_is_idempotent_and_directory_only(self):
        call_command("seed_almaty", stdout=StringIO())
        added = self.client.get(CATALOG, {"city": "almaty", "listing": "real"}).json()
        self.assertGreater(added["count"], 0)
        self.assertFalse(any("source_url" in row for row in added["results"]))
        call_command("seed_almaty", stdout=StringIO())
        self.assertEqual(self.client.get(CATALOG, {"listing": "real"}).json(), added)
        venue = self.client.get(f"{CATALOG}{added['results'][0]['id']}/").json()
        self.assertIsNone(venue["hourly_price_kzt"])
        self.assertEqual(
            self.client.get(f"{CATALOG}{venue['id']}/availability/", {"date": local_today()}).status_code,
            404,
        )
        self.assertEqual(self.client.get(CATALOG, {"listing": "real", "min_price_kzt": 0}).json()["count"], 0)
        self.assertEqual(self.client.get(CATALOG, {"listing": "online"}).json()["count"], 20)

    def test_map_catalog_excludes_fictional_and_unlocated_venues_and_returns_photo_credits(self):
        self.facility(is_sample=True, latitude=43.25, longitude=76.9)
        self.facility(latitude=43.25)
        call_command("seed_almaty", stdout=StringIO())
        response = self.client.get(CATALOG, {"located": "true", "city": "almaty"})
        self.assertEqual(response.status_code, 200)
        rows = response.json()["results"]
        self.assertTrue(rows)
        self.assertTrue(all(row["latitude"] and row["longitude"] and not row["is_sample"] for row in rows))
        venue = Facility.objects.get(source_slug="almaty-central-stadium")
        photo = self.client.get(f"{CATALOG}{venue.pk}/").json()["photos"][0]
        self.assertEqual(photo["url"], "/art/venues/central-stadium-2022.jpg")
        self.assertEqual(photo["credit"]["license"], "CC BY-SA 4.0")

    def test_public_cutover_retires_only_exact_legacy_fixtures_and_keeps_booking_history(self):
        legacy = Facility.objects.get(pk=UUID("20000000-0000-4000-8000-000000000001"))
        player = User.objects.get(role=Role.PLAYER)
        player_client = client_for(player)
        slot = make_slot(legacy)
        historical = reserve(player_client, slot)
        self.assertEqual(historical.status_code, 201)
        fake_same_name = self.facility(name=legacy.name, is_sample=True)
        legacy_key, real_key = sorted(SPRINT6_VENUES)[:2]
        sprint_fixture = self.facility(id=legacy_key, is_sample=True)
        real_reserved_id = self.facility(id=real_key)
        free_slot = make_slot(legacy, start=slot.ends_at)

        output = StringIO()
        call_command("retire_sample_venues", stdout=output)
        call_command("retire_sample_venues", stdout=output)
        self.assertEqual(output.getvalue().splitlines(), [
            "Deactivated 21 legacy sample venues.",
            "Deactivated 0 legacy sample venues.",
        ])
        legacy.refresh_from_db()
        sprint_fixture.refresh_from_db()
        fake_same_name.refresh_from_db()
        real_reserved_id.refresh_from_db()
        self.assertFalse(legacy.is_active)
        self.assertFalse(sprint_fixture.is_active)
        self.assertTrue(fake_same_name.is_active)
        self.assertTrue(real_reserved_id.is_active)

        with override_settings(SHOW_SAMPLE_FACILITIES=False):
            self.assertEqual(self.client.get(CATALOG).json()["count"], 1)
            self.assertEqual(self.client.get(f"{CATALOG}{legacy.pk}/").status_code, 404)
            self.assertEqual(self.client.get(f"{CATALOG}{fake_same_name.pk}/").status_code, 404)
            self.assertEqual(
                self.client.get(f"{CATALOG}{legacy.pk}/availability/", {"date": local_today()}).status_code,
                404,
            )
            self.assertEqual(reserve(player_client, free_slot).status_code, 404)
            receipt = player_client.get(f"/api/v1/bookings/{historical.json()['id']}/")
            self.assertEqual(receipt.status_code, 200)
            self.assertEqual(receipt.json()["facility"]["name"], legacy.name)

    @override_settings(
        CACHES={
            "default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
            "catalog": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": "catalog-invalidation-test",
            },
        }
    )
    def test_public_catalog_cache_invalidates_on_commit_and_only_caches_stable_queries(self):
        caches["catalog"].clear()
        self.assertEqual(self.client.get(CATALOG).json()["count"], 20)
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get(CATALOG).json()["count"], 20)
        with self.captureOnCommitCallbacks(execute=True):
            self.facility()
        self.assertEqual(self.client.get(CATALOG).json()["count"], 21)
        self.client.get(CATALOG, {"date": local_today()})
        # Never cached: one look for automatic schedules to fill, then the count.
        with self.assertNumQueries(2):
            self.client.get(CATALOG, {"date": local_today()})

    def test_pagination_is_stable_and_rejects_nonexistent_pages(self):
        base = self.client.get(CATALOG).json()
        first = self.client.get(CATALOG, {"page_size": 7}).json()
        second = self.client.get(CATALOG, {"page_size": 7, "page": 2}).json()
        self.assertEqual(first["results"] + second["results"], base["results"][:14])
        self.assertIsNotNone(second["previous"])
        self.assertEqual(self.client.get(CATALOG, {"page": 999}).status_code, 404)

    def test_seed_is_deterministic_with_no_existing_record_reset(self):
        before = tuple(Facility.objects.values_list("id", flat=True))
        stored_password = self.owner.password
        Facility.objects.filter(pk=before[0]).update(is_active=False)
        seed()
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.password, stored_password)
        self.assertEqual(tuple(Facility.objects.values_list("id", flat=True)), before)
        self.assertFalse(Facility.objects.get(pk=before[0]).is_active)
        self.assertEqual(FacilityPhoto.objects.count(), 20)
        self.assertEqual(User.objects.count(), 3)

    @override_settings(DEV_MODE=False, DEV_SEED=True)
    def test_seed_is_blocked_outside_development(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())

    def test_lookups_and_health(self):
        self.assertEqual(
            self.client.get("/api/v1/cities/").json(),
            [{"id": self.city.pk, "slug": "almaty", "name": "Almaty"}],
        )
        self.assertEqual(
            self.client.get("/api/v1/sports/").json(),
            [
                {
                    "id": self.sport.pk,
                    "slug": "football",
                    "name": "Football",
                    "team_sport": True,
                    "has_formats": True,
                }
            ],
        )
        self.assertEqual(self.client.get("/api/v1/health/").json(), {"status": "ok"})

    def test_unsafe_photo_urls_are_not_exposed(self):
        facility = Facility.objects.first()
        FacilityPhoto.objects.filter(facility=facility).update(url="//untrusted.example.test/image.png")
        first = self.client.get(CATALOG).json()["results"][0]
        self.assertIsNone(first["cover_photo_url"])
