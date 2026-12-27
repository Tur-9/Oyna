from datetime import datetime, time, timedelta
from uuid import uuid4

from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.community.friends import require_friend
from apps.facilities.models import (
    City,
    ClaimKind,
    Facility,
    FacilitySport,
    SlotClaim,
    Sport,
    VerificationStatus,
)
from apps.facilities.schedule import ALMATY, local_today
from apps.tournaments.models import Tournament, TournamentState

from .capabilities import can_play, playing_q
from .models import OwnerStatus, Role, User

API = "/api/v1/"


def account(name, **extra):
    return User.objects.create_user(f"{name}@example.test", "long-test-password-1", display_name=name, **extra)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def post(user, path, body=None):
    return client_for(user).post(API + path, body or {}, format="json", headers={"Idempotency-Key": uuid4().hex})


@override_settings(DEMO_BOOKING=True)
class RoleRightsTests(TransactionTestCase):
    def setUp(self):
        city, _ = City.objects.get_or_create(slug="almaty", defaults={"name": "Almaty"})
        sport, _ = Sport.objects.get_or_create(slug="football", defaults={"name": "Football"})
        self.venue = Facility.objects.create(
            city=city, name="Listed pitch", address="Street 1", source_slug="listed",
            source_url="https://example.test/", opens_at=None, closes_at=None, hourly_price_kzt=None,
            verification_status=VerificationStatus.APPROVED,
        )
        FacilitySport.objects.create(facility=self.venue, sport=sport)
        self.player = account("player")

    def slot_id(self, hour=12):
        day = local_today() + timedelta(days=1)
        slots = APIClient().get(f"{API}facilities/{self.venue.pk}/availability/", {"date": day}).json()["slots"]
        wanted = datetime.combine(day, time(hour), ALMATY)
        return next(s["id"] for s in slots if datetime.fromisoformat(s["starts_at"]) == wanted)

    def organizer(self, name="organizer", **extra):
        return account(name, role=Role.ORGANIZER, organizer_status=OwnerStatus.APPROVED, **extra)

    def me(self, user):
        return client_for(user).get(API + "auth/me/").json()

    def test_only_accounts_that_play_may_hold_a_time(self):
        admin = account("admin", role=Role.ADMIN, is_staff=True)
        both = self.organizer("both", owner_status=OwnerStatus.APPROVED)
        late = account("late", organizer_status=OwnerStatus.APPROVED)
        pending = account("pending", organizer_status=OwnerStatus.PENDING)
        slot = self.slot_id()
        for user in (self.organizer(), late, admin):
            self.assertEqual(post(user, "demo-checkouts/", {"slot_id": slot}).status_code, 403, user.email)
            self.assertEqual((self.me(user)["can_book"], self.me(user)["can_play"]), (False, False))
        for user in (self.player, both, pending):
            self.assertTrue(self.me(user)["can_book"], user.email)
        self.assertEqual(post(both, "demo-checkouts/", {"slot_id": slot}).status_code, 201)

    def test_organizer_keeps_and_cancels_what_was_booked_before_approval(self):
        user = account("turned")
        checkout = post(user, "demo-checkouts/", {"slot_id": self.slot_id(12)}).json()
        booking = post(user, f"demo-checkouts/{checkout['id']}/pay/", {"method": "DEMO_CARD"}).json()["booking_id"]
        held = post(user, "demo-checkouts/", {"slot_id": self.slot_id(15)}).json()["id"]
        User.objects.filter(pk=user.pk).update(organizer_status=OwnerStatus.APPROVED)
        user.refresh_from_db()

        self.assertTrue(self.me(user)["has_history"])
        client = client_for(user)
        self.assertEqual(client.get(API + "bookings/").json()["count"], 1)
        self.assertEqual(client.get(f"{API}bookings/{booking}/").status_code, 200)
        self.assertEqual(post(user, f"demo-checkouts/{held}/pay/", {"method": "DEMO_CARD"}).status_code, 403)
        self.assertEqual(post(user, f"demo-checkouts/{held}/cancel/").json()["state"], "CANCELLED")
        self.assertEqual(post(user, f"bookings/{booking}/cancel/").json()["status"], "CANCELLED")

    def test_organizer_without_history_has_no_booking_pages(self):
        user = self.organizer()
        self.assertFalse(self.me(user)["has_history"])
        self.assertEqual(client_for(user).get(API + "bookings/").status_code, 403)
        self.assertEqual(client_for(user).get(API + "me/participations/").status_code, 403)

    def test_organizer_cannot_form_teams_or_share_profiles(self):
        user = account("turned", organizer_status=OwnerStatus.APPROVED)
        for response in (
            post(user, "community/teams/create/", {"name": "Team", "sport": "football"}),
            client_for(user).put(API + "community/players/me/", {}, format="json"),
        ):
            self.assertEqual(response.status_code, 403, response.content)

    def test_others_cannot_add_an_organizer(self):
        captain, applicant, member = account("captain"), account("applicant"), account("member")
        for user in (applicant, member):
            client_for(user).put(API + "community/players/me/", {
                "display_name": user.display_name, "is_public": True, "sports": [], "avatar": "",
            }, format="json")
        team = post(captain, "community/teams/create/", {"name": "Team", "sport": "football"})
        self.assertEqual(team.status_code, 201, team.content)
        team = team.json()["id"]
        joined = post(member, f"community/teams/{team}/apply/").json()["id"]
        self.assertEqual(post(captain, f"community/requests/{joined}/decision/", {"action": "accept"}).status_code, 200)
        applied = post(applicant, f"community/teams/{team}/apply/").json()["id"]
        User.objects.filter(pk__in=[applicant.pk, member.pk]).update(organizer_status=OwnerStatus.APPROVED)

        response = post(captain, f"community/requests/{applied}/decision/", {"action": "accept"})
        self.assertEqual(response.status_code, 409, response.content)
        listed = APIClient().get(API + "community/players/").json()
        self.assertEqual(listed["count"], 0, listed)
        self.assertEqual(set(User.objects.filter(playing_q()).values_list("display_name", flat=True)),
                         {"player", "captain"})

    def test_owners_can_be_friends_and_organizers_cannot_ask(self):
        owner = account("owner", role=Role.OWNER, owner_status=OwnerStatus.APPROVED)
        turned = account("turned")
        for user in (owner, turned, self.player):
            client_for(user).put(API + "community/players/me/", {
                "display_name": user.display_name, "is_public": True, "sports": [], "avatar": "",
            }, format="json")
        asked = post(self.player, f"community/players/{owner.pk}/friend/")
        self.assertEqual(asked.status_code, 201, asked.content)
        answer = post(owner, f"community/friends/{asked.json()['friendship']['id']}/accept/")
        self.assertEqual(answer.status_code, 200, answer.content)
        self.assertEqual(require_friend(self.player.pk, owner.pk).pk, owner.pk)
        User.objects.filter(pk=turned.pk).update(organizer_status=OwnerStatus.APPROVED)
        turned.refresh_from_db()
        self.assertEqual(post(turned, f"community/players/{owner.pk}/friend/").status_code, 403)

    def test_database_rule_matches_the_account_rule(self):
        statuses = (None, OwnerStatus.PENDING, OwnerStatus.APPROVED)
        for index, organizer in enumerate(statuses):
            for other, owner in enumerate(statuses):
                account(f"mix{index}{other}", organizer_status=organizer, owner_status=owner)
        account("boss", role=Role.ADMIN, is_staff=True)
        self.assertEqual(
            set(User.objects.filter(playing_q())), {user for user in User.objects.all() if can_play(user)}
        )

    def test_every_owner_plays_like_a_player(self):
        for index, status in enumerate((OwnerStatus.APPROVED, OwnerStatus.PENDING)):
            owner = account(f"owner{index}", role=Role.OWNER, owner_status=status)
            team = post(owner, "community/teams/create/", {"name": f"Team {index}", "sport": "football"})
            self.assertEqual(team.status_code, 201, team.content)
            profile = client_for(owner).put(API + "community/players/me/", {
                "display_name": owner.display_name, "is_public": True, "sports": [], "avatar": "",
            }, format="json")
            self.assertEqual(profile.status_code, 200, profile.content)

            tournament = self.tournament()
            entered = post(owner, f"tournaments/{tournament.pk}/join/")
            self.assertEqual(entered.status_code, 200, entered.content)
        with override_settings(DEMO_BOOKING=False):
            self.assertTrue(self.me(owner)["can_book"])

    def tournament(self):
        host = User.objects.filter(email="host@example.test").first() or account(
            "host", role=Role.OWNER, owner_status=OwnerStatus.APPROVED
        )
        venue, _ = Facility.objects.get_or_create(
            name="Host pitch", owner=host,
            defaults={"city": self.venue.city, "address": "Street 2", "hourly_price_kzt": 5000,
                      "verification_status": VerificationStatus.APPROVED},
        )
        FacilitySport.objects.get_or_create(facility=venue, sport=Sport.objects.get(slug="football"))
        starts = timezone.now() + timedelta(days=3)
        claim = SlotClaim.objects.create(
            facility=venue, kind=ClaimKind.TOURNAMENT, starts_at=starts, ends_at=starts + timedelta(hours=3),
        ) if not Tournament.objects.exists() else None
        if claim is None:
            return Tournament.objects.get()
        return Tournament.objects.create(
            claim=claim, organizer=host, facility=venue, sport=Sport.objects.get(slug="football"), name="Cup", capacity=8,
            starts_at=starts, ends_at=starts + timedelta(hours=3), state=TournamentState.OPEN,
        )

    def test_players_and_admins_cannot_host_tournaments(self):
        admin = account("admin", role=Role.ADMIN, is_staff=True)
        for user in (self.player, admin):
            self.assertEqual(post(user, "organizer/tournaments/").status_code, 403)
