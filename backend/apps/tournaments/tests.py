from io import StringIO

from django.core.management import call_command
from rest_framework.test import APITestCase

from apps.accounts.models import OwnerStatus, Role, User
from apps.bookings.tests import make_slot, reserve
from apps.facilities.models import ClaimKind, Facility, VerificationStatus
from apps.facilities.test_sprint_2 import client_for, mutate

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
        dto = {"slot_id": str(self.slot.pk), "name": "Early", "sport": "football", "capacity": 2}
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
        dto = {"slot_id": str(self.slot.pk), "name": "QA Kaysar Cup", "sport": "football", "capacity": 2}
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
        dto = {"slot_id": str(self.slot.pk), "name": "Owner Cup", "sport": "football", "capacity": 4}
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
        dto = {"slot_id": str(self.slot.pk), "name": "Away Cup", "sport": "football", "capacity": 4}
        created = mutate(stranger, "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual((created.status_code, created.json()["state"]), (201, "PENDING"))
        path = f"/api/v1/tournaments/{created.json()['id']}/"
        self.assertEqual(mutate(stranger, "post", path + "approve/", {}).status_code, 403)
        self.assertEqual(mutate(client_for(self.owner), "post", path + "approve/", {}).status_code, 200)

    def test_players_and_unverified_owners_cannot_create_tournaments(self):
        pending = User.objects.create_user("pending-owner@qa.example.test", role=Role.OWNER,
                                           owner_status=OwnerStatus.PENDING)
        dto = {"slot_id": str(self.slot.pk), "name": "No", "sport": "football", "capacity": 4}
        refused = mutate(client_for(pending), "post", "/api/v1/organizer/tournaments/", dto)
        self.assertEqual(refused.json()["error"]["code"], "ORGANIZER_NOT_VERIFIED")
        player = client_for(self.player)
        self.assertEqual(mutate(player, "post", "/api/v1/organizer/tournaments/", dto).status_code, 403)
        self.assertEqual(player.get("/api/v1/tournaments/venues/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/tournaments/venues/").status_code, 401)
        self.assertFalse(Tournament.objects.exists())
