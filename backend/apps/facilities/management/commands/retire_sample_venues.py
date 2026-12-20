from uuid import NAMESPACE_URL, UUID, uuid5

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.facilities.catalog_cache import invalidate_catalog
from apps.facilities.models import Facility

# These are the primary keys assigned by the original base and Sprint 6 fixture loaders.
SEED_OWNER = UUID("10000000-0000-4000-8000-000000000002")
BASE_VENUES = {UUID(f"20000000-0000-4000-8000-{number:012d}") for number in range(1, 21)}
SPRINT6_VENUES = {
    uuid5(NAMESPACE_URL, f"oyna/sprint-6/{city}-{sport}")
    for city in ("almaty", "astana", "shymkent")
    for sport in ("football", "basketball", "volleyball", "tennis", "padel", "badminton")
}


class Command(BaseCommand):
    help = "Deactivate legacy sample venues without deleting reservations or other records."

    @transaction.atomic
    def handle(self, *args, **options):
        retired = Facility.objects.filter(
            pk__in=BASE_VENUES | SPRINT6_VENUES,
            owner_id=SEED_OWNER,
            is_sample=True,
            is_active=True,
        ).update(is_active=False)
        if retired:
            invalidate_catalog()
        self.stdout.write(f"Deactivated {retired} legacy sample venues.")
