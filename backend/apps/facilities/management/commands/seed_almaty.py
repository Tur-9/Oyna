from datetime import time

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.facilities.models import Facility, VerificationStatus
from apps.facilities.taxonomy import ensure_taxonomies

LISTINGS = [
    {
        "slug": "ks42-arena",
        "name": "КС42 Арена",
        "address": "ул. Коримдик, 18 (хозкорпус)",
        "sports": ("football",),
        "url": "https://qazfootball.kz/ru",
        "hours": (9, 23),
        "coordinates": ("43.313038", "76.995395"),
        "note": "На сайте указано 10 000 ₸/час в будни.",
    },
    {
        "slug": "zhas-kyran",
        "name": "Стадион «Жас Қыран»",
        "address": "ул. Брусиловского, 134А",
        "sports": ("football",),
        "url": "https://jasqyran.kz/ru/rent",
        "coordinates": ("43.243190", "76.879240"),
    },
    {
        "slug": "merey-football",
        "name": "Футбольное поле ТЦ «Мерей»",
        "address": "пр. Суюнбая, 2",
        "sports": ("football",),
        "url": "https://merey.kz/services/sport/arenda-futbolnogo-polya",
        "hours": (10, 23),
    },
    {
        "slug": "kaysar-arena",
        "name": "Kaysar Arena",
        "address": "ул. Айманова, 193а",
        "sports": ("football",),
        "url": "https://footballer.kz/",
        "hours": (9, 23),
        "coordinates": ("43.227660", "76.896251"),
    },
    {
        "slug": "olzha-turan",
        "name": "Olzha Sports «Туран»",
        "address": "ул. Сатпаева, 16–18а",
        "sports": ("football",),
        "url": "https://pole.kz/",
        "hours": (9, 23),
    },
    {
        "slug": "olzha-spartak",
        "name": "Olzha Sports «Спартак»",
        "address": "ул. Гоголя, 1Б",
        "sports": ("football",),
        "url": "https://pole.kz/",
        "note": "По данным площадки, работает круглосуточно.",
    },
    {
        "slug": "abb-arena",
        "name": "ABB ARENA",
        "address": "мкр. Ерменсай, ул. Ж. Ушкемпирова, 26",
        "sports": ("football", "basketball", "volleyball"),
        "url": "https://abbarena.kz/",
    },
    {
        "slug": "stanitsa-tennis",
        "name": "Stanitsa Tennis Club",
        "address": "Кульджинский тракт, 4д",
        "sports": ("tennis", "padel"),
        "url": "https://stanitsa-club.kz/",
        "hours": (7, 23),
        "note": "На сайте указано: теннис от 9 000 ₸/час, падел от 15 000 ₸/час.",
    },
    {
        "slug": "gorky-tennis",
        "name": "Gorky Tennis Park",
        "address": "ул. Коперника, 128",
        "sports": ("tennis",),
        "url": "https://ktf.kz/ru/regions/branches/?id=1",
        "coordinates": ("43.267873", "76.969154"),
    },
    {
        "slug": "alatau-tennis",
        "name": "Теннисный центр «Алатау»",
        "address": "мкр. Нуркент, 14",
        "sports": ("tennis",),
        "url": "https://ktf.kz/ru/regions/branches/?id=1",
    },
]


class Command(BaseCommand):
    help = "Import source-linked Almaty listings without publishing booking slots."

    @transaction.atomic
    def handle(self, *args, **options):
        cities, sports = ensure_taxonomies()
        for listing in LISTINGS:
            hours = listing.get("hours")
            latitude, longitude = listing.get("coordinates", (None, None))
            venue, _ = Facility.objects.update_or_create(
                source_slug=listing["slug"],
                defaults={
                    "city": cities["almaty"],
                    "name": listing["name"],
                    "address": listing["address"],
                    "source_url": listing["url"],
                    "source_note": listing.get("note", ""),
                    "opens_at": time(hours[0]) if hours else None,
                    "closes_at": time(hours[1]) if hours else None,
                    "latitude": latitude,
                    "longitude": longitude,
                    "hourly_price_kzt": None,
                    "verification_status": VerificationStatus.APPROVED,
                },
            )
            venue.sports.set(sports[slug] for slug in listing["sports"])
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(LISTINGS)} Almaty directory listings."))
