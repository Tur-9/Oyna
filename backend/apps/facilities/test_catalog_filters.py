from datetime import time, timedelta

from rest_framework.test import APITestCase

from apps.accounts.models import OwnerStatus, Role, User

from .models import Facility, Sport, VerificationStatus
from .schedule import local_today
from .taxonomy import ensure_taxonomies


class CatalogFilters(APITestCase):
    def setUp(self):
        cities, sports = ensure_taxonomies()
        owner = User.objects.create_user("catalog-owner@qa.example.test", role=Role.OWNER,
                                         owner_status=OwnerStatus.APPROVED)
        self.venue = Facility.objects.create(
            name="QA Arena", address="QA street", owner=owner, city=cities["almaty"], hourly_price_kzt=5000,
            verification_status=VerificationStatus.APPROVED, auto_schedule=True,
            opens_at=time(9), closes_at=time(22),
        )
        self.venue.sports.add(sports["padel"])

    def names(self, **params):
        response = self.client.get("/api/v1/facilities/", params)
        return [row["name"] for row in response.json()["results"]]

    def test_availability_counts_working_hours_that_nobody_has_opened_yet(self):
        day = str(local_today() + timedelta(days=2))
        self.assertFalse(self.venue.slots.exists())
        self.assertEqual(self.names(date=day, available="true"), ["QA Arena"])
        self.assertEqual(self.names(date=day, available="false"), [])

    def test_venue_search_offers_only_sports_with_a_listed_venue(self):
        listed = self.client.get("/api/v1/sports/", {"listed": "true"}).json()
        self.assertEqual([row["slug"] for row in listed], ["padel"])
        self.assertEqual(len(self.client.get("/api/v1/sports/").json()), Sport.objects.count())

    def test_price_range_covers_only_listed_venues(self):
        hidden = Facility.objects.create(
            name="QA Draft", address="QA street", owner=self.venue.owner, city=self.venue.city, hourly_price_kzt=100,
        )
        hidden.sports.add(Sport.objects.get(slug="padel"))
        self.assertEqual(
            self.client.get("/api/v1/facilities/price-range/").json(),
            {"min_price_kzt": 5000, "max_price_kzt": 5000},
        )
