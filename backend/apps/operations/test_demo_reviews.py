from io import StringIO

from django.core.management import call_command
from django.test import TransactionTestCase, override_settings

from apps.bookings.test_demo_booking import API, DemoBookingTests, client_for

from .models import DemoReview, Review


def seed(*args):
    call_command("seed_demo_reviews", *args, stdout=StringIO())


@override_settings(DEMO_BOOKING=True, DEMO_REVIEWS=True)
class DemoReviewSeedTests(TransactionTestCase):
    def setUp(self):
        DemoBookingTests.setUp(self)

    def test_fills_each_venue_once_and_shows_a_labeled_rating(self):
        seed()
        count = DemoReview.objects.filter(facility=self.listing).count()
        self.assertTrue(20 <= count <= 30, count)
        seed()
        self.assertEqual(DemoReview.objects.filter(facility=self.listing).count(), count)
        self.assertFalse(Review.objects.exists())

        client = client_for(self.player)
        rating = client.get(f"{API}facilities/{self.listing.pk}/").json()["rating"]
        self.assertEqual((rating["count"], rating["demo"]), (count, True))
        self.assertTrue(3 <= rating["average"] <= 5)
        for sort in ("newest", "highest", "lowest"):
            page = client.get(f"{API}facilities/{self.listing.pk}/reviews/", {"sort": sort}).json()
            self.assertEqual(page["count"], count)
            self.assertEqual(page["summary"]["count"], count)
            self.assertTrue(all(row["generated"] and row["is_sample"] for row in page["results"]))

    def test_demo_reviews_hide_and_can_be_removed(self):
        seed()
        url = f"{API}facilities/{self.listing.pk}/reviews/"
        with override_settings(DEMO_REVIEWS=False):
            self.assertEqual(client_for(self.player).get(url).json()["count"], 0)
        seed("--delete")
        self.assertFalse(DemoReview.objects.exists())
