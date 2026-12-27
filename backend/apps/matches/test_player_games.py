from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Avatar, OwnerStatus, Role, User
from apps.bookings.models import Booking
from apps.bookings.tests import make_slot, reserve
from apps.community.models import Profile
from apps.facilities.models import Facility, VerificationStatus
from apps.facilities.test_sprint_2 import client_for, mutate
from apps.matches.models import PlayerSeat
from apps.payments.models import PaymentAttempt

PATH = "/api/v1/me/player-games/"


def football_fixture():
    call_command("seed_almaty", stdout=StringIO())
    source = Facility.objects.get(source_slug="kaysar-arena")
    owner = User.objects.create_user("owner@football-qa.example.test", role=Role.OWNER, owner_status=OwnerStatus.APPROVED)
    managed = Facility.objects.create(
        owner=owner, city=source.city, name=source.name, address=source.address, hourly_price_kzt=4001,
        verification_status=VerificationStatus.APPROVED,
    )
    managed.sports.set(source.sports.all())
    host = User.objects.create_user("host@football-qa.example.test")
    players = [
        User.objects.create_user(f"player-{index}@football-qa.example.test", display_name=f"QA player {index}")
        for index in range(3)
    ]
    return source, managed, make_slot(managed, length=90), host, players


def game_path(body):
    return f"/api/v1/player-games/{body['id']}/"


class FootballGameTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.directory, cls.field, cls.slot, cls.host, cls.players = football_fixture()

    def setUp(self):
        self.actor = client_for(self.host)
        self.payload = {
            "slot_id": str(self.slot.pk), "title": "Isolated Kaysar football QA", "capacity": 2, "duration_minutes": 90,
            "expected_total_price_kzt": 6002, "game_format": "4x4", "field_type": "OUTDOOR",
            "surface": "ARTIFICIAL_GRASS", "skill": "BEGINNER", "payment_method": "TRANSFER",
            "automatic_split": True, "comment": "Local test only",
        }

    def create(self, **changes):
        response = mutate(self.actor, "post", PATH, {**self.payload, **changes}, key="new-game")
        self.assertEqual(response.status_code, 201, response.json())
        return response.json()

    def test_authoritative_duration_price_idempotency_and_directory(self):
        original = self.client.get(f"/api/v1/facilities/{self.directory.pk}/").json()
        self.assertFalse(original["online_booking"])
        self.assertEqual(self.client.get(f"/api/v1/facilities/{self.directory.pk}/availability/").status_code, 404)
        self.assertTrue(self.client.get(f"/api/v1/facilities/{self.field.pk}/").json()["online_booking"])
        for change, error in (({"duration_minutes": 60}, "SLOT_CHANGED"),
                              ({"expected_total_price_kzt": 1}, "PRICE_CHANGED")):
            response = mutate(self.actor, "post", PATH, {**self.payload, **change}, key="wrong")
            self.assertEqual(response.status_code, 409, response.json())
            self.assertEqual(response.json()["error"]["code"], error)
            self.assertFalse(Booking.objects.exists())
        game = self.create()
        same = mutate(self.actor, "post", PATH, self.payload, key="new-game")
        self.assertEqual(same.json()["id"], game["id"])
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(game["facility_name"], "Kaysar Arena")
        self.assertEqual(game["duration_minutes"], 90)
        self.assertEqual(game["payment_method"], "TRANSFER")
        self.assertEqual(game["state"], "OPEN")
        self.assertEqual(game["field_cost_kzt"], game["player_price_kzt"] + game["host_share_kzt"])
        self.assertEqual(reserve(client_for(self.players[0]), self.slot).status_code, 409)

    def test_invite_approval_reserve_promotion_removal_and_privacy(self):
        game = self.create(invite_only=True, require_approval=True, reserve_capacity=1)
        path = game_path(game)
        self.assertNotIn(game["id"], [row["id"] for row in self.client.get("/api/v1/player-games/").json()])
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertNotIn("invite_code", self.client.get(path + f'?invite={game["invite_code"]}').json())
        observers = [client_for(user) for user in self.players]
        self.assertEqual(mutate(observers[0], "post", path + "join/", {}).status_code, 404)
        self.assertEqual(mutate(observers[0], "post", path + "leave/", {}).status_code, 404)
        for observer in observers[:2]:
            reply = mutate(observer, "post", path + f'join/?invite={game["invite_code"]}', {})
            self.assertEqual(reply.json()["seat_status"], "PENDING")
        roster = self.actor.get(path).json()["roster"]
        for seat in roster:
            self.assertEqual(mutate(self.actor, "post", path + "approve/", {"seat_id": seat["id"]}).status_code, 200)
        self.assertEqual(observers[0].get(path).json()["seat_status"], "CONFIRMED")
        self.assertEqual(observers[1].get(path).json()["seat_status"], "RESERVE")
        self.assertEqual(mutate(observers[0], "post", path + "leave/", {}).status_code, 200)
        self.assertEqual(observers[1].get(path).json()["seat_status"], "CONFIRMED")
        self.assertEqual(mutate(self.actor, "post", path + "remove/", {"seat_id": roster[1]["id"]}).status_code, 200)
        self.assertEqual(mutate(observers[1], "post", path + f'join/?invite={game["invite_code"]}', {}).status_code, 403)

    def test_host_edits_close_and_reopen_and_player_cannot_edit(self):
        game = self.create()
        path = game_path(game)
        other = client_for(self.players[0])
        self.assertEqual(mutate(other, "patch", path, {"title": "Not mine"}).status_code, 404)
        self.assertEqual(mutate(self.actor, "patch", path, {"title": "Updated Kaysar QA", "capacity": 3}).json()["capacity"], 3)
        self.assertEqual(mutate(self.actor, "post", path + "close/", {}).json()["state"], "CLOSED")
        self.assertEqual(mutate(other, "post", path + "join/", {}).status_code, 409)
        self.assertEqual(mutate(self.actor, "post", path + "reopen/", {}).json()["state"], "OPEN")
        self.assertEqual(mutate(other, "post", path + "join/", {}).json()["seat_status"], "CONFIRMED")
        self.assertEqual(mutate(self.actor, "patch", path, {"payment_method": "CASH"}).status_code, 409)

    def test_participant_actions_and_private_roster_follow_server_state(self):
        game = self.create(reserve_capacity=1)
        path = game_path(game)
        first, second, third = (client_for(user) for user in self.players)
        public = self.client.get(path).json()
        self.assertEqual((public["join_action"], public["free_count"]), ("JOIN", 1))
        self.assertNotIn("roster", public)
        self.assertNotIn("invite_code", public)
        self.assertIsNone(self.actor.get(path).json()["join_action"])
        self.assertIsNone(mutate(first, "post", path + "join/", {}).json()["join_action"])
        self.assertEqual(second.get(path).json()["join_action"], "RESERVE")
        self.assertEqual(mutate(second, "post", path + "join/", {}).json()["seat_status"], "RESERVE")
        self.assertIsNone(third.get(path).json()["join_action"])
        self.assertNotIn("roster", second.get(path).json())
        self.assertEqual(mutate(first, "post", path + "leave/", {}).json()["join_action"], "RESERVE")
        self.assertEqual(second.get(path).json()["seat_status"], "CONFIRMED")

    @override_settings(MOCK_PAYMENTS=False, DEMO_BOOKING=False)
    def test_online_match_payment_is_rejected_without_creating_a_booking(self):
        response = mutate(self.actor, "post", PATH, {**self.payload, "payment_method": "ONLINE"}, key="online")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(Booking.objects.exists())

    @override_settings(MOCK_PAYMENTS=True)
    def test_online_places_are_paid_with_a_mock_payment_and_returned_on_leaving(self):
        path = game_path(self.create(payment_method="ONLINE", reserve_capacity=0))
        first = client_for(self.players[0])
        price = first.get(path).json()["player_price_kzt"]
        self.assertEqual(mutate(first, "post", path + "join/", {}).status_code, 402)
        for body, code in (
            ({"outcome": "success", "amount_kzt": price + 1}, "PRICE_CHANGED"),
            ({"outcome": "failure", "amount_kzt": price}, "PAYMENT_FAILED"),
        ):
            self.assertEqual(mutate(first, "post", path + "join/", body).json()["error"]["code"], code)
        self.assertFalse(PlayerSeat.objects.exists())
        joined = mutate(first, "post", path + "join/", {"outcome": "success", "amount_kzt": price}).json()
        self.assertEqual((joined["seat_status"], joined["seat_payment"], joined["seat_paid_kzt"]),
                         ("CONFIRMED", "PAID", price))
        changed = mutate(self.actor, "patch", path, {"payment_method": "CASH"})
        self.assertEqual(changed.json()["error"]["code"], "PRICE_CHANGED")
        mine = first.get(PATH).json()["participations"]
        self.assertEqual([row["seat_payment"] for row in mine], ["PAID"])
        left = mutate(first, "post", path + "leave/", {}).json()
        self.assertEqual((left["seat_status"], left["seat_payment"]), ("LEFT", "REFUNDED"))
        mine = first.get(PATH).json()["participations"]
        self.assertEqual([row["seat_payment"] for row in mine], ["REFUNDED"])

    @override_settings(DEMO_BOOKING=True)
    def test_demo_publication_pays_for_the_field_with_a_mock_payment(self):
        game = self.create()
        booking = Booking.objects.get(pk=game["booking_id"])
        self.assertTrue(booking.is_demo)
        self.assertEqual(PaymentAttempt.objects.get().amount_kzt, booking.total_price_kzt)

    @override_settings(DEMO_BOOKING=True)
    def test_refused_demo_publication_books_and_pays_nothing(self):
        response = mutate(self.actor, "post", PATH, {**self.payload, "player_price_kzt": 10**6,
                                                     "automatic_split": False}, key="refused")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Booking.objects.exists())
        self.assertFalse(PaymentAttempt.objects.exists())

    def test_public_list_filters_by_format_and_day(self):
        game = self.create()
        day = self.slot.starts_at.astimezone(ZoneInfo("Asia/Almaty")).date()
        for query, expected in (
            ({}, 1), ({"game_format": "4x4"}, 1), ({"game_format": "5x5"}, 0), ({"date": day.isoformat()}, 1),
            ({"date": (day + timedelta(days=1)).isoformat()}, 0),
        ):
            rows = self.client.get("/api/v1/player-games/", query).json()
            self.assertEqual([row["id"] for row in rows], [game["id"]] * expected, query)
        self.assertEqual(self.client.get("/api/v1/player-games/", {"game_format": "2x2"}).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/matches/", {"game_format": "4x4"}).json()["count"], 0)

    @override_settings(MOCK_PAYMENTS=True)
    def test_price_cannot_change_under_a_pending_request(self):
        path = game_path(self.create(require_approval=True))
        mutate(client_for(self.players[0]), "post", path + "join/", {})
        changed = mutate(self.actor, "patch", path, {"payment_method": "ONLINE"})
        self.assertEqual(changed.json()["error"]["code"], "PRICE_CHANGED")

    def test_lineup_names_only_published_profiles_and_the_viewer(self):
        path = game_path(self.create(capacity=3))
        public, private = self.players[0], self.players[1]
        Profile.objects.create(player=public, display_name="Open name", is_public=True)
        pictures = {
            user.pk: Avatar.objects.create(user=user, content_type="image/png", data=b"x").url
            for user in (public, private)
        }
        for user in (public, private):
            mutate(client_for(user), "post", path + "join/", {})
        seen = self.client.get(path).json()["players"]
        self.assertEqual([row["name"] for row in seen], ["", "Open name", ""])
        self.assertEqual([row["avatar_url"] for row in seen], ["", pictures[public.pk], ""])
        self.assertEqual([row["profile_id"] for row in seen], [None, str(public.pk), None])
        own = client_for(private).get(path).json()["players"][2]
        self.assertEqual((own["name"], own["avatar_url"], own["you"]),
                         (private.display_name, pictures[private.pk], True))

    def test_full_match_stops_applications_and_distinguishes_reserve_requests(self):
        game = self.create(require_approval=True, reserve_capacity=1)
        path = game_path(game)
        first, second, third = (client_for(user) for user in self.players)
        self.assertEqual(first.get(path).json()["join_action"], "REQUEST")
        self.assertEqual(mutate(first, "post", path + "join/", {}).json()["seat_status"], "PENDING")
        seat = self.actor.get(path).json()["roster"][0]
        mutate(self.actor, "post", path + "approve/", {"seat_id": seat["id"]})
        self.assertEqual(second.get(path).json()["join_action"], "REQUEST_RESERVE")
        self.assertEqual(mutate(second, "post", path + "join/", {}).json()["seat_status"], "PENDING")
        reserve = next(row for row in self.actor.get(path).json()["roster"] if row["status"] == "PENDING")
        mutate(self.actor, "post", path + "approve/", {"seat_id": reserve["id"]})
        self.assertIsNone(third.get(path).json()["join_action"])
        self.assertEqual(mutate(third, "post", path + "join/", {}).status_code, 409)
        self.assertEqual(len(self.actor.get(path).json()["roster"]), 2)
        self.assertEqual(mutate(first, "post", path + "leave/", {}).status_code, 200)
        self.assertEqual(second.get(path).json()["seat_status"], "CONFIRMED")
        self.assertEqual(third.get(path).json()["join_action"], "REQUEST_RESERVE")

    def test_deadlines_close_signup_and_prevent_leaving_after_cutoff(self):
        deadline = timezone.now() + timedelta(hours=1)
        game = self.create(signup_deadline=deadline.isoformat(), cancellation_deadline=deadline.isoformat())
        path = game_path(game)
        player = client_for(self.players[0])
        self.assertEqual(mutate(player, "post", path + "join/", {}).status_code, 200)
        with patch("apps.matches.player_games.timezone.now", return_value=deadline + timedelta(minutes=1)):
            self.assertEqual(self.client.get(path).json()["state"], "CLOSED")
            self.assertIsNone(self.client.get(path).json()["join_action"])
            self.assertFalse(self.actor.get(path).json()["can_reopen"])
            self.assertEqual(mutate(player, "post", path + "leave/", {}).status_code, 409)
            self.assertEqual(mutate(self.actor, "post", path + "reopen/", {}).status_code, 409)

    def test_reserve_moves_up_after_signup_closes_and_leave_flag_follows_cutoff(self):
        deadline = timezone.now() + timedelta(hours=1)
        game = self.create(reserve_capacity=1, signup_deadline=deadline.isoformat())
        path = game_path(game)
        first, second = (client_for(user) for user in self.players[:2])
        self.assertEqual(mutate(first, "post", path + "join/", {}).json()["seat_status"], "CONFIRMED")
        self.assertEqual(mutate(second, "post", path + "join/", {}).json()["seat_status"], "RESERVE")
        with patch("apps.matches.player_games.timezone.now", return_value=deadline + timedelta(minutes=1)):
            self.assertTrue(first.get(path).json()["can_leave"])
            self.assertFalse(mutate(first, "post", path + "leave/", {}).json()["can_leave"])
            self.assertEqual(second.get(path).json()["seat_status"], "CONFIRMED")


class FootballConcurrencyTests(TransactionTestCase):
    def test_two_players_compete_for_last_place(self):
        _, _, slot, host, other = football_fixture()
        booking = reserve(client_for(host), slot).json()
        created = mutate(client_for(host), "post", PATH, {"booking_id": booking["id"], "title": "Kaysar QA", "capacity": 2})
        self.assertEqual(created.status_code, 201, created.json())
        path = game_path(created.json())
        barrier = Barrier(2)

        def join(user):
            try:
                close_old_connections()
                client = client_for(user)
                barrier.wait(timeout=15)
                return mutate(client, "post", path + "join/", {}).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(join, other[:2])), [200, 409])
        row = self.client.get(path).json()
        self.assertEqual((row["state"], row["player_count"], row["free_count"]), ("FULL", 2, 0))

    def test_approval_and_direct_join_compete_for_last_place(self):
        _, _, slot, host, players = football_fixture()
        actor = client_for(host)
        booking = reserve(actor, slot).json()
        game = mutate(actor, "post", PATH, {
            "booking_id": booking["id"], "title": "Kaysar QA approval race", "capacity": 2, "require_approval": True,
        }).json()
        path = game_path(game)
        self.assertEqual(mutate(client_for(players[0]), "post", path + "join/", {}).json()["seat_status"], "PENDING")
        pending = actor.get(path).json()["roster"][0]
        self.assertTrue(pending["can_approve"])
        self.assertEqual(mutate(actor, "patch", path, {"require_approval": False}).status_code, 200)
        barrier = Barrier(2)

        def action(args):
            user, operation, payload = args
            try:
                close_old_connections()
                client = client_for(user)
                barrier.wait(timeout=15)
                return mutate(client, "post", path + operation + "/", payload).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = executor.map(action, [(host, "approve", {"seat_id": pending["id"]}), (players[1], "join", {})])
            self.assertEqual(sorted(results), [200, 409])
        row = actor.get(path).json()
        self.assertEqual((row["state"], row["player_count"], row["free_count"]), ("FULL", 2, 0))
        self.assertFalse(any(seat["can_approve"] for seat in row["roster"]))
