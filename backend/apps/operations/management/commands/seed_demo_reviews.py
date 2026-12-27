import random
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.facilities.catalog_cache import invalidate_catalog
from apps.facilities.models import Facility
from apps.operations.models import DemoReview

# General impressions only: these venues are real, so no text may claim a fault, a person or an event.
TEXTS = {
    3: ("В целом нормально.", "Среднее впечатление.", "Неплохо, но без особого восторга."),
    4: ("Хорошее впечатление.", "В целом понравилось.", "Хороший вариант для игры."),
    5: ("Отличное впечатление.", "Всё понравилось.", "С удовольствием выбрали бы снова."),
}


def ratings_for(randomizer):
    """20 to 30 marks of 3, 4 or 5 whose average differs from venue to venue."""
    count = randomizer.randint(20, 30)
    total = round(randomizer.uniform(3.1, 4.9) * count)
    marks = [3] * count
    for _ in range(total - 3 * count):
        marks[randomizer.choice([index for index, mark in enumerate(marks) if mark < 5])] += 1
    return marks


class Command(BaseCommand):
    help = "Demo mode: give every published venue labeled demo reviews. Player reviews are never touched."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Remove every demo review.")

    @transaction.atomic
    def handle(self, *args, delete=False, **options):
        if delete or not (settings.DEMO_BOOKING and settings.DEMO_REVIEWS):
            removed, _ = DemoReview.objects.all().delete()
            if removed:
                invalidate_catalog()
            self.stdout.write(f"Removed {removed} demo reviews.")
            return
        now = timezone.now()
        rows = []
        # The lock keeps two instances that start together from filling a venue twice.
        venues = Facility.objects.catalog().select_for_update(of=("self",)).order_by("pk")
        for venue_id in list(venues.values_list("pk", flat=True)):
            if DemoReview.objects.filter(facility_id=venue_id).exists():
                continue
            randomizer = random.Random(str(venue_id))
            rows += [
                DemoReview(
                    facility_id=venue_id,
                    rating=mark,
                    text=randomizer.choice((*TEXTS[mark], "")),
                    created_at=now - timedelta(minutes=randomizer.randint(60, 60 * 24 * 180)),
                )
                for mark in ratings_for(randomizer)
            ]
        DemoReview.objects.bulk_create(rows)
        if rows:
            invalidate_catalog()
        self.stdout.write(f"Added {len(rows)} demo reviews.")
