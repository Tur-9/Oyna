from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.accounts.models import OwnerStatus, Role, User

from .management.commands.seed_managers import EMAILS
from .models import Facility

PASSWORD = "Manager-Test-Password-42"


def seed():
    call_command("seed_almaty", stdout=StringIO())
    call_command("seed_managers", stdout=StringIO())


@override_settings(DEMO_BOOKING=True, MANAGER_PASSWORD=PASSWORD)
class ManagerAccountTests(TestCase):
    def test_venues_are_split_once_and_survive_reimport(self):
        seed()
        managers = list(User.objects.filter(email__in=EMAILS).order_by("email"))
        self.assertEqual(sorted(m.facilities.count() for m in managers), [5, 5, 6])
        self.assertTrue(managers[0].check_password(PASSWORD))
        venue = managers[0].facilities.first()
        venue.name = "Renamed by manager"
        venue.save()
        seed()
        venue.refresh_from_db()
        self.assertEqual((venue.name, venue.owner_id), ("Renamed by manager", managers[0].pk))
        self.assertFalse(Facility.objects.exclude(source_url="", source_note="").exists())
        row = self.client.get(f"/api/v1/facilities/{venue.pk}/").json()
        self.assertNotIn("source_url", row)
        self.assertNotIn("source_note", row)

    def test_a_taken_address_gets_no_venues(self):
        User.objects.create_user(EMAILS[0], PASSWORD, role=Role.OWNER, owner_status=OwnerStatus.PENDING)
        seed()
        self.assertEqual(User.objects.get(email=EMAILS[0]).facilities.count(), 0)
        self.assertEqual(Facility.objects.filter(owner__isnull=True).count(), 6)

    @override_settings(DEMO_BOOKING=False)
    def test_off_without_demo_mode(self):
        seed()
        self.assertFalse(User.objects.filter(email__in=EMAILS).exists())
