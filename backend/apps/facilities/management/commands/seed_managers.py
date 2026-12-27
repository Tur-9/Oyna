from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import OwnerStatus, Role, User
from apps.facilities.catalog_cache import invalidate_catalog
from apps.facilities.models import Facility
from apps.facilities.schedule import working_hours

from .seed_almaty import LISTINGS

EMAILS = tuple(f"manager{number}@oyna.example" for number in (1, 2, 3))


class Command(BaseCommand):
    help = "Demo mode: hand the directory venues to three manager accounts."

    @transaction.atomic
    def handle(self, *args, **options):
        if not (settings.DEMO_BOOKING and settings.MANAGER_PASSWORD):
            self.stdout.write("Manager accounts are off.")
            return
        managers = []
        for number, email in enumerate(EMAILS, 1):
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                validate_password(settings.MANAGER_PASSWORD)
                user = User.objects.create_user(
                    email, settings.MANAGER_PASSWORD, display_name=f"Oyna manager {number}",
                    role=Role.OWNER, owner_status=OwnerStatus.APPROVED,
                )
            managers.append(user)
        # Never give venues to an address that someone else registered or an admin has since blocked.
        ready = [u.is_active and u.owner_status == OwnerStatus.APPROVED for u in managers]
        order = {listing["slug"]: index for index, listing in enumerate(LISTINGS)}
        venues = Facility.objects.select_for_update().filter(owner__isnull=True, source_slug__in=order)
        given = 0
        for venue in venues:
            index = order[venue.source_slug] % len(managers)
            if not ready[index]:
                continue
            venue.opens_at, venue.closes_at = working_hours(venue)
            venue.hourly_price_kzt = venue.hourly_price_kzt or settings.DEMO_HOURLY_PRICE_KZT
            venue.owner = managers[index]
            venue.source_url = venue.source_note = ""
            venue.auto_schedule = True
            venue.save()
            given += 1
        if given:
            invalidate_catalog()
        self.stdout.write(f"Gave {given} directory venues to manager accounts.")
