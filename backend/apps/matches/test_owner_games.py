from uuid import uuid4

from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import OwnerStatus, Role, User
from apps.bookings.models import Booking, BookingStatus
from apps.bookings.owner import statistics
from apps.bookings.tests import make_slot, venue_fixture
from apps.facilities.models import SlotClaim
from apps.facilities.test_sprint_2 import client_for, fixture, mutate

from .models import PlayerGame

HOSTED = "/api/v1/me/player-games/"


def book(client, slot):
    return mutate(client, "post", "/api/v1/demo-checkouts/", {"slot_id": str(slot.pk)}, key=str(uuid4()))


def path(venue):
    return f"/api/v1/owner/facilities/{venue.pk}/player-games/"


@override_settings(DEMO_BOOKING=True)
class OwnerGameTests(APITestCase):
    def setUp(self):
        self.owner, self.city, self.sport = fixture()
        self.venue = venue_fixture(self.owner, self.city, self.sport, "Own field")
        self.slot = make_slot(self.venue)
        self.owner_client = client_for(self.owner)
        self.player = User.objects.create_user("player@example.test")
        self.player_client = client_for(self.player)
        self.payload = {
            "slot_id": str(self.slot.pk), "expected_total_price_kzt": 9999, "title": "Own match", "capacity": 3,
        }

    def open(self, client=None, key="open-1", **changes):
        return mutate(client or self.owner_client, "post", path(self.venue), {**self.payload, **changes}, key=key)

    def game(self, **changes):
        response = self.open(**changes)
        self.assertEqual(response.status_code, 201, response.json())
        return response.json()

    def action(self, client, game, action, data=None):
        return mutate(client, "post", f"/api/v1/player-games/{game['id']}/{action}/", data or {})

    def test_owner_takes_the_time_without_paying_and_players_join(self):
        game = self.game()
        self.assertEqual((game["player_price_kzt"], game["player_count"], game["free_count"]), (3333, 1, 2))
        self.assertTrue(game["own_venue"])
        booking = Booking.objects.get()
        self.assertEqual((booking.player_id, booking.is_demo), (self.owner.pk, False))
        self.assertEqual(self.open().json()["id"], game["id"])
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(book(self.player_client, self.slot).status_code, 409)
        self.assertEqual([row["id"] for row in APIClient().get("/api/v1/player-games/").json()], [game["id"]])
        self.assertEqual(self.action(self.player_client, game, "join").status_code, 200)

    def test_owner_who_does_not_play_leaves_every_place_to_players(self):
        game = self.game(host_plays=False, free=True, capacity=2)
        self.assertEqual((game["player_price_kzt"], game["player_count"], game["free_count"]), (0, 0, 2))
        self.assertEqual(game["players"], [])
        other = client_for(User.objects.create_user("second@example.test"))
        for client in (self.player_client, other):
            self.assertEqual(self.action(client, game, "join").status_code, 200)
        third = client_for(User.objects.create_user("third@example.test"))
        self.assertEqual(self.action(third, game, "join").json()["error"]["code"], "CAPACITY_FULL")

    def test_closed_match_takes_the_time_but_is_not_listed(self):
        game = self.game(invite_only=True)
        self.assertEqual(APIClient().get("/api/v1/player-games/").json(), [])
        self.assertTrue(game["invite_code"])
        self.assertEqual(book(self.player_client, self.slot).status_code, 409)

    def test_taken_time_another_owner_and_players_are_refused(self):
        self.assertEqual(book(self.player_client, self.slot).status_code, 201)
        self.assertEqual(self.open().status_code, 409)
        other = User.objects.create_user("other@example.test", role=Role.OWNER, owner_status=OwnerStatus.APPROVED)
        self.assertEqual(self.open(client_for(other), key="open-2").status_code, 404)
        self.assertEqual(self.open(self.player_client, key="open-3").status_code, 403)
        self.assertEqual(PlayerGame.objects.count(), 0)

    def test_ordinary_booking_of_the_own_field_stays_forbidden(self):
        self.assertEqual(book(self.owner_client, self.slot).json()["error"]["code"], "OWN_VENUE")

    def test_cancelling_frees_the_time(self):
        game = self.game()
        self.assertEqual(self.action(self.owner_client, game, "cancel").json()["state"], "CANCELLED")
        self.assertEqual(Booking.objects.get().status, BookingStatus.CANCELLED)
        self.assertFalse(SlotClaim.objects.filter(released_at__isnull=True).exists())
        self.assertEqual(book(self.player_client, self.slot).status_code, 201)

    def test_own_matches_are_counted_apart_and_never_as_value(self):
        self.game()
        report = statistics(self.owner.pk)
        self.assertEqual((report["value"], report["own_matches"], report["online"]["count"]), (0, 1, 0))
        analytics = self.owner_client.get("/api/v1/owner/analytics/").json()
        self.assertEqual(analytics["bookings"]["booking_value"], 0)

    def test_price_stays_the_share_or_nothing_after_editing(self):
        game = self.game()
        url = f"/api/v1/player-games/{game['id']}/"
        edited = mutate(self.owner_client, "patch", url, {"player_price_kzt": 9999, "capacity": 9})
        self.assertEqual(edited.json()["player_price_kzt"], 1111, edited.json())
        self.assertEqual(self.action(self.player_client, game, "join").status_code, 200)
        self.assertEqual(mutate(self.owner_client, "patch", url, {"capacity": 3}).status_code, 409)

    def test_own_match_is_not_split_or_listed_with_paid_bookings(self):
        owner = User.objects.create_user("both@example.test", owner_status=OwnerStatus.APPROVED)
        venue = venue_fixture(owner, self.city, self.sport, "Second own field")
        client = client_for(owner)
        response = mutate(client, "post", path(venue), {**self.payload, "slot_id": str(make_slot(venue).pk)}, key="b-1")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(client.get("/api/v1/bookings/").json()["results"], [])
        row = client.get("/api/v1/owner/bookings/").json()["results"][0]
        self.assertEqual((row["own_match"], row["player_game_id"]), (True, response.json()["id"]))
        split = mutate(client, "post", f"/api/v1/bookings/{row['id']}/split/",
                       {"mode": "EQUAL", "invitees": [str(self.player.pk)], "shares": []}, key="s-1")
        self.assertEqual(split.json()["error"]["code"], "OWN_VENUE", split.json())

    def test_organizer_account_can_manage_what_it_hosts(self):
        organizer = User.objects.create_user("org@example.test", role=Role.ORGANIZER)
        client = client_for(organizer)
        response = mutate(client, "post", HOSTED, {
            "slot_id": str(self.slot.pk), "duration_minutes": 60, "expected_total_price_kzt": 9999,
            "title": "Organized", "capacity": 4,
        }, key="o-1")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(len(client.get(HOSTED).json()["games"]), 1)
        self.assertEqual(self.action(client, response.json(), "close").status_code, 200)

    def test_owner_joins_and_hosts_on_another_field_like_a_player(self):
        other = User.objects.create_user("other@example.test", role=Role.OWNER, owner_status=OwnerStatus.APPROVED)
        client = client_for(other)
        game = self.game()
        self.assertEqual(self.action(client, game, "join").status_code, 200)
        self.assertEqual(len(client.get(HOSTED).json()["participations"]), 1)
        field = venue_fixture(other, self.city, self.sport, "Other field")
        slot = make_slot(field)
        response = mutate(self.owner_client, "post", HOSTED, {
            "slot_id": str(slot.pk), "duration_minutes": 60, "expected_total_price_kzt": 9999,
            "title": "Away match", "capacity": 4,
        }, key="away-1")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertFalse(response.json()["own_venue"])
