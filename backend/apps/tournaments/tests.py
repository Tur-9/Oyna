from datetime import time, timedelta
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import OwnerStatus, Role, User
from apps.bookings.tests import make_slot, reserve
from apps.community.models import Membership, Team
from apps.facilities.models import ClaimKind, Facility, Sport, VerificationStatus
from apps.facilities.schedule import ALMATY
from apps.facilities.test_sprint_2 import client_for, mutate
from apps.operations.models import Notification

from .models import Tournament


class VenueQa(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_almaty", stdout=StringIO())
        cls.directory = Facility.objects.get(source_slug="kaysar-arena")
        cls.owner = User.objects.create_user("venue-owner@qa.example.test", role=Role.OWNER,
                                             owner_status=OwnerStatus.APPROVED)
        cls.venue = Facility.objects.create(
            name=cls.directory.name, address=cls.directory.address, owner=cls.owner, city=cls.directory.city,
            hourly_price_kzt=1500, verification_status=VerificationStatus.APPROVED,
        )
        cls.venue.sports.set(cls.directory.sports.all())
        cls.slot = make_slot(cls.venue)
        cls.player = User.objects.create_user("first-player@qa.example.test", display_name="QA Player")
        cls.other = User.objects.create_user("second-player@qa.example.test")
        cls.organizer = User.objects.create_user("organizer@qa.example.test", role=Role.ORGANIZER,
                                                 organizer_status=OwnerStatus.APPROVED)
        cls.stranger = User.objects.create_user("other-owner@qa.example.test", role=Role.OWNER,
                                                owner_status=OwnerStatus.APPROVED)

    def dto(self, name, days=1, capacity=4, first=None, start_time="11:00"):
        first = first or self.slot.starts_at.astimezone(ALMATY).date()
        return {"venue_id": str(self.venue.pk), "name": name, "sport": "football", "capacity": capacity,
                "start_time": start_time,
                "start_date": str(first), "end_date": str(first + timedelta(days=days - 1))}

    def test_organizer_registration_does_not_grant_owner_or_staff_privileges(self):
        response = mutate(self.client, "post", "/api/v1/auth/register/", {
            "email": "new-organizer@qa.example.test", "display_name": "QA Tournament Organizer",
            "password": "QA-only_organizer!4738", "role": "ORGANIZER",
            "verification": {"first_name": "Aru", "last_name": "Test", "phone": "+7 700 000 00 00", "consent": True},
        })
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email="new-organizer@qa.example.test")
        self.assertEqual(user.role, Role.ORGANIZER)
        self.assertFalse(user.is_staff)
        self.assertEqual(user.organizer_status, OwnerStatus.PENDING)
        unverified = client_for(user)
        dto = self.dto("Early", capacity=2)
        refused = mutate(unverified, "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual(refused.json()["error"]["code"], "ORGANIZER_NOT_VERIFIED")
        self.assertIsNone(user.owner_status)
        client = client_for(user)
        self.assertEqual(client.get("/api/v1/owner/tournaments/").status_code, 403)
        self.assertEqual(client.get("/api/v1/admin/owners/").status_code, 403)

    def test_owner_approval_registration_and_cancellation_for_a_qa_copy_of_a_verified_venue(self):
        organizer = client_for(self.organizer)
        owner = client_for(self.owner)
        player = client_for(self.player)
        route = "/api/v1/organizer/tournaments/"
        dto = self.dto("QA Kaysar Cup", capacity=2)
        self.assertEqual(mutate(player, "post", route, dto).status_code, 403)
        created = mutate(organizer, "post", route, dto)
        self.assertEqual(created.status_code, 201)
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(mutate(client_for(self.stranger), "post", path + "approve/", {}).status_code, 403)
        self.assertEqual(mutate(owner, "post", path + "approve/", {}).status_code, 200)
        self.assertEqual(self.client.get(path).json()["facility_name"], "Kaysar Arena")
        self.assertEqual(reserve(player, self.slot).status_code, 409)
        self.assertEqual(mutate(player, "post", path + "join/", {}).json()["entry_count"], 1)
        self.assertEqual(mutate(player, "post", path + "join/", {}).json()["entry_count"], 1)
        self.assertEqual(organizer.get(path).json()["registrants"], ["QA Player"])
        self.assertNotIn("registrants", self.client.get(path).json())
        self.assertEqual(mutate(organizer, "post", path + "close/", {}).status_code, 200)
        self.assertEqual(mutate(client_for(self.other), "post", path + "join/", {}).status_code, 409)
        self.assertEqual(mutate(organizer, "post", path + "cancel/", {}).status_code, 200)
        row = Tournament.objects.select_related("claim").get()
        self.assertEqual(row.claim.kind, ClaimKind.TOURNAMENT)
        self.assertIsNotNone(row.claim.released_at)
        self.assertEqual(reserve(player, self.slot).status_code, 201)
        self.assertEqual(self.client.get(f"/api/v1/facilities/{self.directory.pk}/availability/").status_code, 404)

    def test_player_match_uses_own_booking_and_disappears_after_booking_cancellation(self):
        player = client_for(self.player)
        other = client_for(self.other)
        booking = reserve(player, self.slot).json()
        dto = {"title": "QA Kaysar match", "capacity": 2, "booking_id": booking["id"]}
        route = "/api/v1/me/player-games/"
        self.assertEqual(mutate(other, "post", route, dto).status_code, 404)
        game = mutate(player, "post", route, dto)
        self.assertEqual(game.status_code, 201)
        path = f"/api/v1/player-games/{game.json()['id']}/"
        self.assertEqual(mutate(other, "post", path + "join/", {}).json()["player_count"], 2)
        self.assertEqual(mutate(other, "post", path + "join/", {}).json()["player_count"], 2)
        self.assertEqual(mutate(other, "post", path + "cancel/", {}).status_code, 403)
        self.assertEqual(mutate(player, "post", f"/api/v1/bookings/{booking['id']}/cancel/", {}, key="stop").status_code, 200)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertFalse(other.get(path).json()["open"])

    def test_owner_tournament_on_own_venue_opens_immediately_and_reserves_the_time(self):
        owner = client_for(self.owner)
        venues = owner.get("/api/v1/tournaments/venues/").json()
        self.assertEqual([(row["id"], row["own"]) for row in venues], [(str(self.venue.pk), True)])
        dto = self.dto("Owner Cup", capacity=4)
        created = mutate(owner, "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual((created.status_code, created.json()["state"]), (201, "OPEN"))
        self.assertTrue(created.json()["organizer_verified"])
        self.assertEqual(self.client.get(f"/api/v1/tournaments/{created.json()['id']}/").status_code, 200)
        self.assertEqual(reserve(client_for(self.player), self.slot).status_code, 409)
        taken = mutate(owner, "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual(taken.status_code, 409)
        self.assertEqual(Tournament.objects.count(), 1)

    def test_owner_needs_the_venue_owner_to_approve_a_tournament_elsewhere(self):
        stranger = client_for(self.stranger)
        dto = self.dto("Away Cup", capacity=4)
        created = mutate(stranger, "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual((created.status_code, created.json()["state"]), (201, "PENDING"))
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        self.assertEqual(mutate(stranger, "post", path + "approve/", {}).status_code, 403)
        self.assertEqual(mutate(client_for(self.owner), "post", path + "approve/", {}).status_code, 200)

    def test_a_sport_the_venue_does_not_list_is_left_to_the_venue_owner(self):
        dto = {**self.dto("Chess evening"), "sport": "chess"}
        created = mutate(client_for(self.organizer), "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual(created.json()["sport"], "chess")
        path = f"/api/v1/tournaments/{created.json()['id']}/approve/"
        self.assertEqual(mutate(client_for(self.owner), "post", path, {}).status_code, 200)

    def test_players_and_unverified_owners_cannot_create_tournaments(self):
        pending = User.objects.create_user("pending-owner@qa.example.test", role=Role.OWNER,
                                           owner_status=OwnerStatus.PENDING)
        dto = self.dto("No", capacity=4)
        refused = mutate(client_for(pending), "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual(refused.json()["error"]["code"], "ORGANIZER_NOT_VERIFIED")
        player = client_for(self.player)
        self.assertEqual(mutate(player, "post", "/api/v1/organizer/tournaments/", dto).status_code, 403)
        self.assertEqual(player.get("/api/v1/tournaments/venues/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/tournaments/venues/").status_code, 401)
        self.assertFalse(Tournament.objects.exists())

    def test_tournament_takes_whole_days_and_never_overlaps_existing_bookings(self):
        owner = client_for(self.owner)
        route = "/api/v1/organizer/tournaments/"
        day = self.slot.starts_at.astimezone(ALMATY)
        last_day = make_slot(self.venue, self.slot.starts_at + timedelta(days=2))
        booking = reserve(client_for(self.player), last_day)
        self.assertEqual(booking.status_code, 201)
        refused = mutate(owner, "post", route, self.dto("Three days", days=3))
        self.assertEqual(refused.status_code, 409)
        self.assertFalse(Tournament.objects.exists())

        created = mutate(owner, "post", route, self.dto("Two days", days=2))
        self.assertEqual(created.status_code, 201)
        row = Tournament.objects.select_related("claim").get()
        starts, ends = row.claim.starts_at.astimezone(ALMATY), row.claim.ends_at.astimezone(ALMATY)
        self.assertIsNone(row.claim.slot_id)
        self.assertEqual((starts.date(), starts.time()), (day.date(), self.venue.opens_at or time(9)))
        self.assertEqual((ends.date(), ends.time()),
                         (day.date() + timedelta(days=1), self.venue.closes_at or time(22)))
        second_day = make_slot(self.venue, self.slot.starts_at + timedelta(days=1, hours=2))
        self.assertEqual(reserve(client_for(self.other), second_day).status_code, 409)

    def test_pending_request_cannot_be_approved_over_a_later_booking(self):
        route = "/api/v1/organizer/tournaments/"
        created = mutate(client_for(self.organizer), "post", route, self.dto("Pending"))
        self.assertEqual(created.status_code, 201)
        self.assertEqual(reserve(client_for(self.player), self.slot).status_code, 201)
        path = f"/api/v1/tournaments/{created.json()['id']}/approve/"
        self.assertEqual(mutate(client_for(self.owner), "post", path, {}).status_code, 409)
        self.assertEqual(Tournament.objects.get().state, "PENDING")

    def test_dates_must_be_future_ordered_open_and_at_most_fourteen_days(self):
        owner = client_for(self.owner)
        route = "/api/v1/organizer/tournaments/"
        today = timezone.localdate(timezone=ALMATY)
        for dto, status in (
            (self.dto("Long", days=15), 400),
            (self.dto("Reversed", days=0), 400),
            (self.dto("Past", first=today - timedelta(days=1)), 409),
        ):
            self.assertEqual(mutate(owner, "post", route, dto).status_code, status, dto["name"])
        first = self.slot.starts_at.astimezone(ALMATY).date()
        self.venue.closed_dates = [str(first)]
        self.venue.save(update_fields=["closed_dates"])
        self.assertEqual(mutate(owner, "post", route, self.dto("Closed")).status_code, 409)
        self.assertFalse(Tournament.objects.exists())

    def test_booked_tournament_locks_working_hours(self):
        owner = client_for(self.owner)
        created = mutate(owner, "post", "/api/v1/organizer/tournaments/", self.dto("Locked"))
        self.assertEqual(created.status_code, 201)
        url = f"/api/v1/owner/facilities/{self.venue.pk}/"
        self.assertEqual(mutate(owner, "patch", url, {"opens_at": "06:00"}).status_code, 409)

    def test_start_time_is_announced_while_the_venue_is_held_from_opening(self):
        owner = client_for(self.owner)
        route = "/api/v1/organizer/tournaments/"
        late = mutate(owner, "post", route, self.dto("Night", start_time="23:30"))
        self.assertEqual(late.status_code, 409)
        self.assertEqual(mutate(owner, "post", route, self.dto("Noon", start_time="12:00")).status_code, 201)
        row = Tournament.objects.select_related("claim").get()
        self.assertEqual(row.starts_at.astimezone(ALMATY).time(), time(12))
        self.assertEqual(row.claim.starts_at.astimezone(ALMATY).time(), self.venue.opens_at or time(9))

    def test_organizer_request_notifies_the_owner_and_waits_in_their_requests(self):
        route = "/api/v1/organizer/tournaments/"
        self.assertEqual(mutate(client_for(self.organizer), "post", route, self.dto("Asked")).status_code, 201)
        notice = Notification.objects.get(recipient=self.owner)
        self.assertEqual((notice.kind, notice.title), ("TOURNAMENT_REQUEST", "Asked"))
        owner = client_for(self.owner)
        requests = owner.get("/api/v1/owner/tournaments/?pending=1").json()
        self.assertEqual([row["name"] for row in requests], ["Asked"])
        self.assertEqual(client_for(self.stranger).get("/api/v1/owner/tournaments/?pending=1").json(), [])
        mutate(owner, "post", f"/api/v1/tournaments/{requests[0]['id']}/cancel/", {})
        self.assertEqual(owner.get("/api/v1/owner/tournaments/?pending=1").json(), [])

    def test_owner_edit_on_own_venue_moves_the_reservation_and_checks_the_new_days(self):
        owner = client_for(self.owner)
        created = mutate(owner, "post", "/api/v1/organizer/tournaments/", self.dto("Mine"))
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        first = self.slot.starts_at.astimezone(ALMATY).date()
        busy = make_slot(self.venue, self.slot.starts_at + timedelta(days=3))
        self.assertEqual(reserve(client_for(self.player), busy).status_code, 201)
        refused = mutate(owner, "patch", path, self.dto("Mine", first=first + timedelta(days=3)))
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(reserve(client_for(self.other), self.slot).status_code, 409)

        moved = mutate(owner, "patch", path, self.dto("Renamed", days=2, first=first + timedelta(days=1)))
        self.assertEqual((moved.status_code, moved.json()["state"], moved.json()["name"]), (200, "OPEN", "Renamed"))
        self.assertEqual(reserve(client_for(self.other), self.slot).status_code, 201)
        row = Tournament.objects.select_related("claim").get()
        self.assertIsNone(row.claim.released_at)
        self.assertEqual(row.claim.starts_at.astimezone(ALMATY).date(), first + timedelta(days=1))

    def test_organizer_edit_needs_approval_again_only_when_days_or_sport_change(self):
        organizer, owner = client_for(self.organizer), client_for(self.owner)
        created = mutate(organizer, "post", "/api/v1/organizer/tournaments/", self.dto("Asked"))
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        mutate(owner, "post", path + "approve/", {})
        renamed = mutate(organizer, "patch", path, self.dto("New name", start_time="13:00"))
        self.assertEqual((renamed.status_code, renamed.json()["state"]), (200, "OPEN"))
        self.assertEqual(Notification.objects.filter(recipient=self.owner).count(), 1)

        longer = mutate(organizer, "patch", path, self.dto("New name", days=2))
        self.assertEqual((longer.status_code, longer.json()["state"]), (200, "PENDING"))
        self.assertEqual(Notification.objects.filter(recipient=self.owner).count(), 2)
        self.assertEqual(reserve(client_for(self.player), self.slot).status_code, 201)
        self.assertEqual(mutate(owner, "post", path + "approve/", {}).status_code, 409)

    def test_only_the_creator_edits_and_capacity_keeps_registered_players(self):
        owner = client_for(self.owner)
        created = mutate(owner, "post", "/api/v1/organizer/tournaments/", self.dto("Mine", capacity=4))
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        for client in (client_for(self.organizer), client_for(self.stranger)):
            self.assertEqual(mutate(client, "patch", path, self.dto("Stolen")).status_code, 404)
        self.assertEqual(mutate(client_for(self.player), "patch", path, self.dto("Stolen")).status_code, 403)
        for player in (self.player, self.other):
            mutate(client_for(player), "post", path + "join/", {})
        Tournament.objects.update(capacity=4)
        extra = User.objects.create_user("third-player@qa.example.test")
        mutate(client_for(extra), "post", path + "join/", {})
        self.assertEqual(mutate(owner, "patch", path, self.dto("Mine", capacity=2)).status_code, 409)
        self.assertTrue(owner.get(path).json()["can_edit"])

    def test_edit_keeps_registration_closed_tells_players_and_rejects_a_stale_approval(self):
        organizer, owner, player = (client_for(user) for user in (self.organizer, self.owner, self.player))
        created = mutate(organizer, "post", "/api/v1/organizer/tournaments/", self.dto("Asked"))
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        mutate(owner, "post", path + "approve/", {})
        mutate(player, "post", path + "join/", {})
        mutate(organizer, "post", path + "close/", {})
        seen = organizer.get(path).json()
        stale = {"venue_id": seen["facility_id"], "sport": seen["sport"], "starts_at": seen["starts_at"],
                 "ends_at": seen["ends_at"]}
        mutate(organizer, "patch", path, self.dto("Asked", days=2))
        self.assertTrue(Notification.objects.filter(recipient=self.player, kind="TOURNAMENT_CHANGED").exists())
        self.assertEqual(player.get(path).status_code, 200)
        self.assertEqual(mutate(owner, "post", path + "approve/", stale).status_code, 409)
        approved = mutate(owner, "post", path + "approve/", {})
        self.assertEqual(approved.json()["state"], "CLOSED")
        mutate(organizer, "patch", path, self.dto("Asked", days=3))
        self.assertEqual(mutate(player, "post", path + "leave/", {}).json()["entry_count"], 0)

    def make_team(self, captain, *members, sport="football", name="QA United"):
        team = Team.objects.create(captain=captain, name=name, city=self.venue.city,
                                   sport=Sport.objects.get(slug=sport))
        Membership.objects.create(team=team, player=captain, role="CAPTAIN")
        for member in members:
            Membership.objects.create(team=team, player=member, role="MEMBER")
        return team

    def test_captain_registers_a_team_and_no_player_is_in_twice(self):
        owner, captain, rival = client_for(self.owner), client_for(self.player), client_for(self.other)
        dto = {**self.dto("League", capacity=2), "by_teams": True, "game_format": "3x3"}
        created = mutate(owner, "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual((created.status_code, created.json()["game_format"]), (201, "3x3"))
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        mate = User.objects.create_user("mate@qa.example.test", display_name="Mate")
        third, fourth, fifth = (User.objects.create_user(f"extra{i}@qa.example.test") for i in range(3))
        team = self.make_team(self.player, mate, third)
        overlap = self.make_team(self.other, mate, fourth, fifth, name="Overlap")
        wrong = self.make_team(self.other, sport="basketball", name="Hoops")

        def join(client, item):
            return mutate(client, "post", path + "join-team/", {"team_id": str(item.pk)})

        self.assertEqual(mutate(captain, "post", path + "join/", {}).status_code, 409)
        self.assertEqual(join(rival, team).status_code, 403)
        self.assertEqual(join(rival, wrong).json()["error"]["code"], "WRONG_SPORT")
        self.assertEqual(join(captain, team).json()["entry_count"], 1)
        self.assertEqual(join(captain, team).json()["entry_count"], 1)
        self.assertEqual(join(rival, overlap).json()["error"]["code"], "PLAYER_ALREADY_ENTERED")
        seen = client_for(mate).get(path).json()
        self.assertEqual((seen["joined"], seen["teams"][0]["player_count"]), (True, 3))
        self.assertEqual(mutate(owner, "patch", path, {**dto, "by_teams": False}).status_code, 409)

        left = mutate(captain, "post", path + "leave-team/", {"team_id": str(team.pk)})
        self.assertEqual(left.json()["entry_count"], 0)
        self.assertEqual(join(rival, overlap).json()["entry_count"], 1)

    def test_a_registered_roster_follows_the_team(self):
        owner, captain = client_for(self.owner), client_for(self.player)
        dto = {**self.dto("Roster", capacity=2), "by_teams": True}
        path = f"/api/v1/tournaments/{mutate(owner, 'post', '/api/v1/organizer/tournaments/', dto).json()['id']}/"
        mate = User.objects.create_user("leaver@qa.example.test", display_name="Leaver")
        team = self.make_team(self.player, mate)
        body = {"team_id": str(team.pk)}
        mutate(captain, "post", path + "join-team/", body)
        self.assertTrue(Notification.objects.filter(recipient=mate, kind="TOURNAMENT_TEAM").exists())

        teams = f"/api/v1/community/teams/{team.pk}/"
        self.assertEqual(mutate(client_for(mate), "post", teams + "leave/", {}).status_code, 204)
        self.assertFalse(client_for(mate).get(path).json()["joined"])
        newcomer = User.objects.create_user("new@qa.example.test", display_name="New")
        Membership.objects.create(team=team, player=newcomer, role="MEMBER")
        self.assertTrue(captain.get(path).json()["my_teams"][0]["outdated"])
        mutate(captain, "post", path + "join-team/", body)
        seen = captain.get(path).json()
        self.assertEqual((seen["my_teams"][0]["outdated"], seen["teams"][0]["player_count"]), (False, 2))

        changed = mutate(captain, "put", teams + "edit/", {"name": team.name, "sport": "basketball"})
        self.assertEqual(changed.json()["error"]["code"], "TEAM_IN_TOURNAMENT")

    def test_a_football_team_needs_a_full_side(self):
        owner, captain = client_for(self.owner), client_for(self.player)
        dto = {**self.dto("Sides", capacity=2), "by_teams": True, "game_format": "3x3"}
        path = f"/api/v1/tournaments/{mutate(owner, 'post', '/api/v1/organizer/tournaments/', dto).json()['id']}/"
        mates = [User.objects.create_user(f"side{i}@qa.example.test") for i in range(2)]
        team = self.make_team(self.player, mates[0])
        body = {"team_id": str(team.pk)}
        refused = mutate(captain, "post", path + "join-team/", body)
        self.assertEqual(refused.json()["error"]["code"], "ROSTER_TOO_SMALL")
        Membership.objects.create(team=team, player=mates[1], role="MEMBER")
        self.assertEqual(mutate(captain, "post", path + "join-team/", body).json()["entry_count"], 1)

        mutate(client_for(mates[1]), "post", f"/api/v1/community/teams/{team.pk}/leave/", {})
        for client in (captain, owner):
            self.assertEqual(client.get(path).json()["teams"][0]["missing"], 1)
        self.assertNotIn("missing", self.client.get(path).json()["teams"][0])
        self.assertEqual(captain.get(path).json()["entry_count"], 1)

    @override_settings(MOCK_PAYMENTS=True)
    def test_a_paid_place_exists_only_after_a_successful_mock_payment(self):
        owner, player = client_for(self.owner), client_for(self.player)
        dto = {**self.dto("Paid"), "entry_fee_kzt": 3000}
        path = f"/api/v1/tournaments/{mutate(owner, 'post', '/api/v1/organizer/tournaments/', dto).json()['id']}/"

        def join(body):
            response = mutate(player, "post", path + "join/", body)
            return response.status_code, response.json().get("error", {}).get("code")

        self.assertEqual(join({}), (402, "PAYMENT_REQUIRED"))
        self.assertEqual(join({"outcome": "success", "amount_kzt": 1}), (409, "PRICE_CHANGED"))
        self.assertEqual(join({"outcome": "failure", "amount_kzt": 3000}), (409, "PAYMENT_FAILED"))
        self.assertEqual(player.get(path).json()["entry_count"], 0)
        self.assertEqual(join({"outcome": "success", "amount_kzt": 3000}), (200, None))
        self.assertEqual(player.get(path).json()["paid_kzt"], 3000)
        changed = mutate(owner, "patch", path, {**dto, "entry_fee_kzt": 5000})
        self.assertEqual(changed.json()["error"]["code"], "ENTRIES_EXIST")

    @override_settings(MOCK_PAYMENTS=True)
    def test_a_captain_pays_one_fee_for_the_team(self):
        owner, captain = client_for(self.owner), client_for(self.player)
        dto = {**self.dto("Paid teams"), "by_teams": True, "entry_fee_kzt": 9000}
        path = f"/api/v1/tournaments/{mutate(owner, 'post', '/api/v1/organizer/tournaments/', dto).json()['id']}/"
        mate = User.objects.create_user("paid-mate@qa.example.test")
        body = {"team_id": str(self.make_team(self.player, mate).pk)}
        self.assertEqual(mutate(captain, "post", path + "join-team/", body).status_code, 402)
        paid = mutate(captain, "post", path + "join-team/", {**body, "outcome": "success", "amount_kzt": 9000})
        self.assertEqual(paid.json()["entry_count"], 1)
        self.assertEqual(captain.get(path).json()["my_teams"][0]["paid_kzt"], 9000)
        self.assertNotIn("paid_kzt", captain.get(path).json())

    def test_a_private_tournament_opens_only_with_its_password(self):
        owner, player = client_for(self.owner), client_for(self.player)
        route = "/api/v1/organizer/tournaments/"
        dto = {**self.dto("Secret"), "is_private": True}
        self.assertEqual(mutate(owner, "post", route, dto).json()["error"]["code"], "PASSWORD_NEEDED")
        dto["password"] = "kickoff-7"
        key = mutate(owner, "post", route, dto).json()["id"]
        path = f"/api/v1/tournaments/{key}/"
        self.assertNotEqual(Tournament.objects.get(pk=key).access_password, "kickoff-7")

        listed = next(row for row in self.client.get("/api/v1/tournaments/").json() if row["id"] == key)
        for seen in (listed, self.client.get(path).json(), player.get(path).json()):
            self.assertTrue(seen["locked"])
            self.assertNotIn("facility_name", seen)
        for action in ("join", "leave"):
            refused = mutate(player, "post", path + action + "/", {})
            self.assertEqual(refused.json()["error"]["code"], "PASSWORD_REQUIRED")
        wrong = mutate(player, "post", path + "unlock/", {"password": "nope"})
        self.assertEqual(wrong.json()["error"]["code"], "WRONG_PASSWORD")
        self.assertEqual(mutate(player, "post", path + "unlock/", {"password": "kickoff-7"}).status_code, 204)
        self.assertIn("facility_name", player.get(path).json())

        # A new password shuts out whoever has not entered, and keeps in whoever has.
        other = client_for(self.other)
        mutate(other, "post", path + "unlock/", {"password": "kickoff-7"})
        self.assertEqual(mutate(player, "post", path + "join/", {}).status_code, 200)
        self.assertEqual(mutate(owner, "patch", path, {**dto, "password": "second-half"}).status_code, 200)
        self.assertTrue(other.get(path).json()["locked"])
        self.assertTrue(player.get(path).json()["joined"])

        # Guessing runs out, including with the right password.
        for _ in range(4):
            mutate(other, "post", path + "unlock/", {"password": "guess"})
        self.assertEqual(mutate(other, "post", path + "unlock/", {"password": "second-half"}).status_code, 429)

        opened = mutate(owner, "patch", path, {**dto, "is_private": False})
        self.assertFalse(opened.json()["is_private"])

    def test_nobody_takes_part_in_their_own_tournament(self):
        owner, captain = client_for(self.owner), client_for(self.player)
        route = "/api/v1/organizer/tournaments/"

        def create(**extra):
            key = mutate(owner, "post", route, {**self.dto(extra.pop("name")), **extra}).json()["id"]
            return f"/api/v1/tournaments/{key}/"

        solo = create(name="Own solo")
        refused = mutate(owner, "post", solo + "join/", {})
        self.assertEqual(refused.json()["error"]["code"], "ORGANIZER_CANNOT_ENTER")

        self.slot.starts_at += timedelta(days=1)
        teams = create(name="Own teams", by_teams=True)
        own = self.make_team(self.owner, self.other, name="Hosts")
        refused = mutate(owner, "post", teams + "join-team/", {"team_id": str(own.pk)})
        self.assertEqual(refused.json()["error"]["code"], "ORGANIZER_CANNOT_ENTER")
        # Another captain's team enters without the organizer who belongs to it.
        guests = self.make_team(self.player, self.owner, name="Guests")
        joined = mutate(captain, "post", teams + "join-team/", {"team_id": str(guests.pk)})
        self.assertEqual(joined.status_code, 200)
        seen = owner.get(teams).json()
        self.assertEqual((seen["joined"], seen["teams"][0]["player_count"]), (False, 1))
        self.assertFalse(captain.get(teams).json()["my_teams"][0]["outdated"])

    def test_formats_and_teams_exist_only_in_sports_that_have_them(self):
        owner = client_for(self.owner)
        route = "/api/v1/organizer/tournaments/"
        for extra, code in (({"by_teams": True}, "NOT_A_TEAM_SPORT"), ({"game_format": "5x5"}, "NO_GAME_FORMAT")):
            refused = mutate(owner, "post", route, {**self.dto("Tennis"), "sport": "tennis", **extra})
            self.assertEqual(refused.json()["error"]["code"], code)
        volleyball = mutate(owner, "post", route, {**self.dto("Volley"), "sport": "volleyball", "game_format": "5x5"})
        self.assertEqual(volleyball.json()["error"]["code"], "NO_GAME_FORMAT")
        rules = {row["slug"]: (row["team_sport"], row["has_formats"]) for row in self.client.get("/api/v1/sports/").json()}
        self.assertEqual((rules["football"], rules["volleyball"], rules["tennis"]),
                         ((True, True), (True, False), (False, False)))
        player = client_for(self.player)
        team = {"name": "Rackets", "sport": "tennis"}
        self.assertEqual(mutate(player, "post", "/api/v1/community/teams/create/", team).status_code, 400)
        old = self.make_team(self.player, sport="tennis", name="Old club")
        path = f"/api/v1/community/teams/{old.pk}/edit/"
        self.assertEqual(mutate(player, "put", path, {"name": "Old club 2", "sport": "tennis"}).status_code, 200)
