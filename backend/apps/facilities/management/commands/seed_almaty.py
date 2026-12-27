from datetime import time

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.facilities.listing_texts import LISTING_TEXTS
from apps.facilities.models import Facility, FacilityPhoto, VerificationStatus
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
        "photo": {
            "filename": "spartak-stadium-2022.jpg",
            "alt_text": "Стадион «Спартак», 2022 год",
            "commons_page": "Spartak-Almaty_2022a.jpg",
        },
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
    {
        "slug": "maqsat-tennis",
        "name": "Maqsat Tennis",
        "address": "ул. Абиша Кекилбайулы, 191",
        "sports": ("tennis",),
        "url": "https://tennis-academy.kz/maqsat",
        "note": "Крытые теннисные корты.",
    },
    {
        "slug": "maqsat-padel",
        "name": "Maqsat Padel",
        "address": "ул. Алишера Навои, 298А",
        "sports": ("padel",),
        "url": "https://tennis-academy.kz/padel",
        "coordinates": ("43.202403", "76.888979"),
        "note": "Открытые падел-корты.",
    },
    {
        "slug": "abylaikhan-sports",
        "name": "Спортивный комплекс «Абылай хан»",
        "address": "пр. Сейфуллина, 14",
        "sports": ("football", "basketball", "volleyball"),
        "url": "https://abylaikhan.taplink.ws/",
        "coordinates": ("43.333712", "76.945762"),
    },
    {
        "slug": "olzha-zharokova",
        "name": "Olzha Sports «Олжа»",
        "address": "ул. Жарокова, 24/1",
        "sports": ("football",),
        "url": "https://pole.kz/",
        "note": "По данным площадки, работает круглосуточно.",
    },
    {
        "slug": "olzha-kaznu",
        "name": "Olzha Sports «КазНУ»",
        "address": "пр. Аль-Фараби, 71/20а, территория КазНУ",
        "sports": ("football",),
        "url": "https://pole.kz/",
        "note": "По данным площадки, работает круглосуточно.",
    },
    {
        "slug": "almaty-central-stadium",
        "name": "Центральный стадион Алматы",
        "address": "ул. Сатпаева, 29/3 (территория стадиона)",
        "sports": ("football",),
        "url": "https://centralstadium.kz/arenda-sportivnyh-sooruzheniy/",
        "coordinates": ("43.238331", "76.924350"),
        "photo": {
            "filename": "central-stadium-2022.jpg",
            "alt_text": "Центральный стадион Алматы, 2022 год",
            "commons_page": "Ortalyq-Almaty_2022c.jpg",
        },
    },
]


class Command(BaseCommand):
    help = "Import source-linked Almaty listings without publishing booking slots."

    @transaction.atomic
    def handle(self, *args, **options):
        cities, sports = ensure_taxonomies()
        for listing in LISTINGS:
            # Managers own these now; importing again must not overwrite what they changed.
            if Facility.objects.filter(source_slug=listing["slug"], owner__isnull=False).exists():
                continue
            hours = listing.get("hours")
            latitude, longitude = listing.get("coordinates", (None, None))
            description, formats = LISTING_TEXTS[listing["slug"]]
            # Text and formats are set only on new rows, so a later import keeps any edit.
            texts = {"description": description, "game_formats": list(formats)}
            values = {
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
            }
            venue, _ = Facility.objects.update_or_create(
                source_slug=listing["slug"], defaults=values, create_defaults={**values, **texts}
            )
            venue.sports.set(sports[slug] for slug in listing["sports"])
            if photo := listing.get("photo"):
                FacilityPhoto.objects.update_or_create(
                    facility=venue,
                    url=f"/art/venues/{photo['filename']}",
                    defaults={
                        "alt_text": photo["alt_text"],
                        "credit_author": "CD",
                        "credit_source_url": f"https://commons.wikimedia.org/wiki/File:{photo['commons_page']}",
                        "credit_license": "CC BY-SA 4.0",
                        "credit_license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
                    },
                )
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(LISTINGS)} Almaty directory listings."))
