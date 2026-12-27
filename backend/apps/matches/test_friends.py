from itertools import count
from uuid import uuid4

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Role, User
from apps.bookings.tests import make_slot, venue_fixture
from apps.community.models import Friendship, Profile
from apps.facilities.test_sprint_2 import client_for, date_at, fixture, mutate
from apps.operations.models import NoticeKind, Notification

from .models import OpenMatch, PlayerGame, PlayerSeat, SeatStatus
from .tests import match_action, publish

FRIENDS = "/api/v1/community/friends/"
HOSTED = "/api/v1/me/player-games/"


def player(name, *, public=True):
    user = User.objects.create_user(f"{name.lower()}@friends.example.test", display_name=name)
    if public:
        Profile.objects.create(player=user, display_name=name, is_public=True)
    return user


class Fixtures(APITestCase):
    def setUp(self):
        self.ana, self.bek, self.cam = player("Ana"), player("Bek"), player("Cam")
        self.a, self.b, self.c = client_for(self.ana), client_for(self.bek), client_for(self.cam)

    def ask(self, client, other):
        return mutate(client, "post", f"/api/v1/community/players/{other.pk}/friend/", {})

    def act(self, client, row, action):
        return mutate(client, "post", f"{FRIENDS}{row}/{action}/", {})

    def befriend(self, client, other_client, me, other):
        row = self.ask(client, other).json()["friendship"]["id"]
        self.assertEqual(self.act(other_client, row, "accept").status_code, 200)
        return row


class FriendshipTests(Fixtures):
    def test_request_accept_and_remove(self):
        sent = self.ask(self.a, self.bek)
        self.assertEqual((sent.status_code, sent.json()["friendship"]["status"]), (201, "OUTGOING"))
        self.assertEqual(self.ask(self.a, self.bek).status_code, 200)
        self.assertEqual(Friendship.objects.count(), 1)
        row = sent.json()["friendship"]["id"]
        self.assertEqual(self.b.get(FRIENDS).json()[0]["status"], "INCOMING")
        self.assertEqual(self.act(self.a, row, "accept").status_code, 403)
        self.assertEqual(self.act(self.c, row, "remove").status_code, 404)
        self.assertEqual(self.act(self.b, row, "accept").json()["friendship"]["status"], "FRIENDS")
        self.assertEqual(self.a.get(FRIENDS).json()[0]["player"]["display_name"], "Bek")
        self.assertEqual(
            list(Notification.objects.order_by("created_at").values_list("kind", flat=True)),
            [NoticeKind.FRIEND_REQUEST, NoticeKind.FRIEND_ACCEPTED],
        )
        self.assertEqual(self.act(self.a, row, "remove").status_code, 200)
        self.assertEqual(self.b.get(FRIENDS).json(), [])

    def test_repeated_requests_and_unpublished_names_stay_quiet(self):
        for _ in range(3):
            row = self.ask(self.a, self.bek).json()["friendship"]["id"]
            self.act(self.a, row, "remove")
        self.assertEqual(Notification.objects.count(), 1)
        row = self.ask(self.a, self.bek).json()["friendship"]["id"]
        Profile.objects.filter(pk=self.bek.pk).update(is_public=False)
        self.assertEqual(self.act(self.b, row, "accept").json()["error"]["code"], "PUBLIC_PROFILE_REQUIRED")

    def test_asking_back_accepts_and_a_published_profile_is_needed(self):
        self.ask(self.a, self.bek)
        self.assertEqual(self.ask(self.b, self.ana).json()["friendship"]["status"], "FRIENDS")
        hidden = player("Dana", public=False)
        self.assertEqual(self.ask(self.a, hidden).status_code, 404)
        self.assertEqual(self.ask(client_for(hidden), self.ana).json()["error"]["code"], "PUBLIC_PROFILE_REQUIRED")
        self.assertEqual(self.ask(self.a, self.ana).status_code, 409)


@override_settings(DEMO_BOOKING=True)
class PlacesAndInvitesTests(Fixtures):
    def setUp(self):
        super().setUp()
        owner, city, sport = fixture()
        self.venue = venue_fixture(owner, city, sport, "Friends field")
        self.owner_client = client_for(owner)
        self.hours = count(10)

    def game(self, **changes):
        response = mutate(self.a, "post", HOSTED, {
            "slot_id": str(make_slot(self.venue, date_at(hour=next(self.hours))).pk), "duration_minutes": 60, "expected_total_price_kzt": 9999,
            "title": "With friends", "capacity": 4, **changes,
        }, key=str(uuid4()))
        self.assertEqual(response.status_code, 201, response.json())
        return response.json()

    def game_action(self, client, game, action, data=None):
        return mutate(client, "post", f"/api/v1/player-games/{game['id']}/{action}/", data or {})

    def places(self, game, client=None):
        body = (client or self.a).get(f"/api/v1/player-games/{game['id']}/").json()
        return {row["name"]: row["place"] for row in body["players"]}

    def test_choosing_and_changing_places_on_a_player_match(self):
        game = self.game()
        self.assertEqual(self.places(game), {"Ana": 1})
        self.assertEqual(self.game_action(self.b, game, "join", {"place": 1}).json()["error"]["code"], "PLACE_TAKEN")
        self.assertFalse(PlayerSeat.objects.exists())
        self.assertEqual(self.game_action(self.b, game, "join", {"place": 3}).status_code, 200)
        self.assertEqual(self.game_action(self.c, game, "join").status_code, 200)
        self.assertEqual(self.places(game), {"Ana": 1, "Cam": 2, "Bek": 3})
        self.assertEqual(self.game_action(self.a, game, "place", {"place": 4}).status_code, 200)
        self.assertEqual(self.game_action(self.c, game, "place", {"place": 3}).status_code, 409)
        self.assertEqual(self.game_action(self.c, game, "place", {"place": 5}).status_code, 409)
        self.assertEqual(self.game_action(self.b, game, "leave").status_code, 200)
        self.assertEqual(self.places(game), {"Ana": 4, "Cam": 2})
        self.assertEqual(self.game_action(self.b, game, "place", {"place": 1}).status_code, 409)
        self.assertEqual(self.game_action(self.b, game, "join", {"place": 1}).status_code, 200)
        self.assertEqual(self.places(game), {"Bek": 1, "Cam": 2, "Ana": 4})

    def test_reserve_and_approved_players_get_free_places(self):
        game = self.game(capacity=2, reserve_capacity=1)
        self.assertEqual(self.game_action(self.b, game, "join", {"place": 2}).status_code, 200)
        self.assertEqual(self.game_action(self.c, game, "join").status_code, 200)
        self.assertEqual(self.game_action(self.b, game, "leave").status_code, 200)
        self.assertEqual(self.places(game), {"Ana": 1, "Cam": 2})

        asked = self.game(require_approval=True)
        self.assertEqual(self.game_action(self.b, asked, "join").status_code, 200)
        seat = PlayerSeat.objects.get(game_id=asked["id"], status=SeatStatus.PENDING)
        self.assertEqual(self.game_action(self.a, asked, "approve", {"seat_id": seat.pk}).status_code, 200)
        self.assertEqual(self.places(asked), {"Ana": 1, "Bek": 2})

    def test_older_matches_without_places_still_show_everyone(self):
        game = self.game()
        PlayerSeat.objects.create(game_id=game["id"], player=self.bek)
        PlayerGame.objects.update(host_place=None)
        self.assertEqual(self.places(game), {"Ana": 1, "Bek": 2})

    def test_only_players_invite_their_friends(self):
        game = self.game(capacity=3)
        invite = {"player_id": str(self.cam.pk)}
        self.assertEqual(self.game_action(self.a, game, "invite", invite).json()["error"]["code"], "NOT_FRIENDS")
        self.befriend(self.a, self.c, self.ana, self.cam)
        self.befriend(self.b, self.c, self.bek, self.cam)
        self.assertEqual(self.game_action(self.b, game, "invite", invite).status_code, 403)
        for _ in range(2):
            self.assertEqual(self.game_action(self.a, game, "invite", invite).status_code, 200)
        notice = Notification.objects.get(kind=NoticeKind.MATCH_INVITED)
        self.assertEqual((notice.recipient_id, notice.detail, notice.location),
                         (self.cam.pk, "Ana", f"/player-games/{game['id']}"))
        self.assertEqual(self.game_action(self.b, game, "join").status_code, 200)
        self.assertEqual(self.game_action(self.c, game, "join").status_code, 200)
        self.befriend(self.a, client_for(extra := player("Eli")), self.ana, extra)
        full = self.game_action(self.a, game, "invite", {"player_id": str(extra.pk)})
        self.assertEqual(full.json()["error"]["code"], "CAPACITY_FULL")

    def test_a_chosen_place_is_not_silently_dropped(self):
        game = self.game(require_approval=True)
        response = self.game_action(self.b, game, "join", {"place": 2})
        self.assertEqual(response.json()["error"]["code"], "PLACE_UNAVAILABLE", response.json())
        self.assertFalse(PlayerSeat.objects.exists())

    def test_a_private_match_needs_the_password_unless_the_host_invited(self):
        refused = mutate(self.a, "post", HOSTED, {
            "slot_id": str(make_slot(self.venue, date_at(hour=19)).pk), "duration_minutes": 60,
            "expected_total_price_kzt": 9999, "title": "No password", "capacity": 4, "is_private": True,
        }, key="no-password")
        self.assertEqual(refused.json()["error"]["code"], "PASSWORD_NEEDED", refused.json())
        game = self.game(is_private=True, password="secret-1", title="Hidden")
        url = f"/api/v1/player-games/{game['id']}/"
        listed = self.b.get("/api/v1/player-games/").json()[0]
        self.assertEqual((listed["locked"], "players" in listed, "comment" in listed), (True, False, False))
        self.assertTrue(self.b.get(url).json()["locked"])
        self.assertEqual(self.game_action(self.b, game, "join").json()["error"]["code"], "PASSWORD_REQUIRED")
        self.assertTrue(self.game_action(self.b, game, "leave").json()["locked"])
        wrong = mutate(self.b, "post", f"{url}unlock/", {"password": "secret-2"})
        self.assertEqual(wrong.json()["error"]["code"], "WRONG_PASSWORD")
        self.assertEqual(mutate(self.b, "post", f"{url}unlock/", {"password": "secret-1"}).status_code, 204)
        self.assertEqual(self.b.get(url).json()["title"], "Hidden")
        self.assertEqual(self.game_action(self.b, game, "join").status_code, 200)

        self.befriend(self.a, self.c, self.ana, self.cam)
        self.befriend(self.b, self.c, self.bek, self.cam)
        invite = {"player_id": str(self.cam.pk)}
        self.assertEqual(self.game_action(self.b, game, "invite", invite).status_code, 403)
        self.assertEqual(self.game_action(self.a, game, "invite", invite).status_code, 200)
        self.assertNotIn("locked", self.c.get(url).json())
        self.assertEqual(self.game_action(self.c, game, "join").status_code, 200)

        # Without a new password the old one stays; turning it public drops it.
        kept = mutate(self.a, "patch", url, {"is_private": True})
        self.assertTrue(kept.json()["is_private"], kept.json())
        self.assertFalse(mutate(self.a, "patch", url, {"is_private": False}).json()["is_private"])
        self.assertFalse(PlayerGame.objects.get(pk=game["id"]).access_password)

    def test_only_the_hosts_invitation_opens_a_match_made_private(self):
        game = self.game()
        url = f"/api/v1/player-games/{game['id']}/"
        self.befriend(self.b, self.c, self.bek, self.cam)
        self.assertEqual(self.game_action(self.b, game, "join").status_code, 200)
        self.assertEqual(self.game_action(self.b, game, "invite", {"player_id": str(self.cam.pk)}).status_code, 200)
        self.assertEqual(mutate(self.a, "patch", url, {"is_private": True, "password": "secret-1"}).status_code, 200)
        self.assertTrue(self.c.get(url).json()["locked"])

    def test_open_match_places_and_invites(self):
        published = publish(self.owner_client, make_slot(self.venue, date_at(hour=18)))
        self.assertEqual(published.status_code, 201, published.content)
        match = OpenMatch.objects.get()
        url = f"/api/v1/matches/{match.pk}"
        joined = mutate(self.a, "post", f"{url}/join/", {"seat": 5}, key="a-5")
        self.assertEqual(joined.status_code, 201, joined.json())
        taken = mutate(self.b, "post", f"{url}/join/", {"seat": 5}, key="b-5")
        self.assertEqual(taken.json()["error"]["code"], "PLACE_TAKEN")
        self.assertEqual(match_action(self.b, match).status_code, 201)
        self.assertEqual(mutate(self.a, "post", f"{url}/place/", {"seat": 1}).status_code, 409)
        self.assertEqual(mutate(self.a, "post", f"{url}/place/", {"seat": 10}).status_code, 204)
        self.assertEqual(mutate(self.c, "post", f"{url}/place/", {"seat": 2}).status_code, 404)
        self.assertEqual(sorted(match.participations.values_list("seat", flat=True)), [1, 10])

        invite = {"player_id": str(self.cam.pk)}
        self.befriend(self.a, self.c, self.ana, self.cam)
        self.assertEqual(mutate(self.c, "post", f"{url}/invite/", invite).status_code, 403)
        self.assertEqual(mutate(self.a, "post", f"{url}/invite/", invite).status_code, 204)
        self.assertEqual(Notification.objects.get(kind=NoticeKind.MATCH_INVITED).location, f"/matches/{match.pk}")

    def test_a_friend_who_can_no_longer_play_cannot_be_invited(self):
        game = self.game()
        self.befriend(self.a, self.b, self.ana, self.bek)
        User.objects.filter(pk=self.bek.pk).update(role=Role.ORGANIZER)
        response = self.game_action(self.a, game, "invite", {"player_id": str(self.bek.pk)})
        self.assertEqual(response.status_code, 404)
