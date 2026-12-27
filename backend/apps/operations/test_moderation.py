from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Role, User
from apps.community.models import Team
from apps.facilities.models import City, Sport
from apps.facilities.test_sprint_2 import client_for, mutate
from apps.matches.test_player_games import PATH, football_fixture, game_path

from .models import AuditEntry, NoticeKind, Notification

API = "/api/v1"
PUBLIC = "/api/v1/player-games/"
REASON = {"confirmed": True, "reason": "Offensive match title"}


class MatchNoticeAndModerationTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.directory, cls.field, cls.slot, cls.host, cls.players = football_fixture()
        cls.admin = User.objects.create_user("admin@moderation.example.test", role=Role.ADMIN, is_staff=True)

    def setUp(self):
        User.objects.filter(pk=self.host.pk).update(display_name="Named host")
        self.host.refresh_from_db()

    def create(self, **changes):
        payload = {
            "slot_id": str(self.slot.pk), "title": "Evening game", "capacity": 4, "duration_minutes": 90,
            "expected_total_price_kzt": 6002, "game_format": "5x5", "payment_method": "CASH", **changes,
        }
        response = mutate(client_for(self.host), "post", PATH, payload, key="moderation-game")
        self.assertEqual(response.status_code, 201, response.json())
        return response.json()

    def kinds(self, user):
        return list(Notification.objects.filter(recipient=user).exclude(
            kind__startswith="BOOKING").order_by("created_at").values_list("kind", flat=True))

    def test_host_and_players_are_told_and_host_is_named(self):
        game = self.create(require_approval=True)
        player = client_for(self.players[0])
        joined = mutate(player, "post", game_path(game) + "join/", {})
        self.assertEqual(joined.status_code, 200, joined.json())
        self.assertEqual(joined.json()["players"][0]["name"], "Named host")
        self.assertEqual(self.client.get(game_path(game)).json()["players"][0]["name"], "")
        self.assertEqual(self.client.get(PUBLIC).json()[0]["players"][0]["name"], "")
        self.assertIsNone(joined.json()["players"][0]["profile_id"])
        self.assertEqual(self.kinds(self.host), [NoticeKind.PLAYER_GAME_REQUEST])
        seat = client_for(self.host).get(game_path(game)).json()["roster"][0]["id"]
        mutate(client_for(self.host), "post", game_path(game) + "approve/", {"seat_id": seat})
        self.assertEqual(self.kinds(self.players[0]), [NoticeKind.PLAYER_GAME_CONFIRMED])
        mutate(client_for(self.host), "post", game_path(game) + "cancel/", {})
        self.assertEqual(self.kinds(self.players[0])[-1], NoticeKind.PLAYER_GAME_CANCELLED)

    def test_admin_cancels_a_match_once_with_a_reason(self):
        game = self.create()
        mutate(client_for(self.players[0]), "post", game_path(game) + "join/", {})
        path = f"{API}/admin/player-matches/{game['id']}/cancel/"
        self.assertEqual(mutate(client_for(self.players[0]), "post", path, REASON).status_code, 403)
        done = mutate(client_for(self.admin), "post", path, REASON)
        self.assertEqual((done.status_code, done.json()["state"]), (200, "CANCELLED"), done.json())
        self.assertEqual(mutate(client_for(self.admin), "post", path, REASON).status_code, 409)
        notice = Notification.objects.get(recipient=self.players[0], kind=NoticeKind.ADMIN_REMOVED)
        self.assertEqual(notice.detail, REASON["reason"])
        self.assertTrue(AuditEntry.objects.filter(action="MATCH_CANCELLED").exists())
        listed = client_for(self.admin).get(f"{API}/admin/records/player-matches/?state=CANCELLED").json()
        self.assertEqual(listed["count"], 1)

    def test_removed_team_disappears_and_its_members_are_told(self):
        team = Team.objects.create(
            captain=self.players[0], name="Rude name", city=City.objects.first(),
            sport=Sport.objects.get(slug="football"),
        )
        team.memberships.create(player=self.players[0], role="CAPTAIN")
        done = mutate(client_for(self.admin), "post", f"{API}/admin/teams/{team.pk}/cancel/", REASON)
        self.assertEqual(done.status_code, 200, done.json())
        self.assertEqual(self.client.get(f"{API}/community/teams/{team.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"{API}/community/teams/").json()["count"], 0)
        self.assertEqual(self.kinds(self.players[0]), [NoticeKind.ADMIN_REMOVED])

    @override_settings(DEMO_BOOKING=False)
    def test_split_invitation_link_admits_a_player_without_a_public_profile(self):
        game = self.create()
        booking = client_for(self.host).get(game_path(game)).json()["booking_id"]
        split = f"{API}/bookings/{booking}/split/"
        invite = {"mode": "EQUAL", "invitees": [str(self.players[1].pk)], "shares": []}
        self.assertEqual(mutate(client_for(self.host), "post", split, invite).status_code, 400)
        code = client_for(self.host).get(split).json()["invite_code"]
        join = f"{API}/splits/join/{code}/"
        self.assertFalse(client_for(self.players[1]).get(join).json()["joined"])
        self.assertTrue(mutate(client_for(self.players[1]), "post", join, {}).json()["joined"])
        listed = client_for(self.host).get(split).json()["candidates"]
        self.assertEqual([row["id"] for row in listed], [str(self.players[1].pk)])
        sent = mutate(client_for(self.host), "post", split, invite, key="split")
        self.assertEqual(sent.status_code, 201, sent.json())
        self.assertEqual(client_for(self.players[2]).get(join).status_code, 409)
        self.assertEqual(client_for(self.players[2]).get(f"{API}/splits/join/forged/").status_code, 404)

    @override_settings(DEMO_BOOKING=True, MOCK_PAYMENTS=False)
    def test_demo_site_lets_an_invited_player_pay_a_share(self):
        game = self.create()
        booking = client_for(self.host).get(game_path(game)).json()["booking_id"]
        self.assertTrue(client_for(self.host).get(f"{API}/bookings/{booking}/").json()["split_payment_enabled"])
        split = f"{API}/bookings/{booking}/split/"
        code = client_for(self.host).get(split).json()["invite_code"]
        invited = client_for(self.players[1])
        mutate(invited, "post", f"{API}/splits/join/{code}/", {})
        invite = {"mode": "EQUAL", "invitees": [str(self.players[1].pk)], "shares": []}
        group = mutate(client_for(self.host), "post", split, invite, key="demo-split").json()["id"]
        share = next(row for row in invited.get(f"{API}/splits/{group}/").json()["shares"] if row["mine"])
        path = f"{API}/splits/shares/{share['id']}"
        mutate(invited, "post", f"{path}/decision/", {"action": "accept"}, key="accept")
        mutate(invited, "post", f"{path}/simulate/", {"action": "start", "attempt": 1}, key="start")
        paid = mutate(invited, "post", f"{path}/simulate/", {"action": "success", "attempt": 1}, key="pay")
        self.assertEqual(paid.json()["group"]["amounts"]["PAID"], share["amount_kzt"], paid.json())
