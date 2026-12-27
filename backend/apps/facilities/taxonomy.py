from .models import City, Sport

CITY_NAMES = {"almaty": "Almaty", "astana": "Astana", "shymkent": "Shymkent"}
# Listed in the order people are offered them: the most booked sports first.
SPORT_NAMES = {
    "football": "Football",
    "futsal": "Futsal",
    "basketball": "Basketball",
    "volleyball": "Volleyball",
    "beach-volleyball": "Beach volleyball",
    "tennis": "Tennis",
    "table-tennis": "Table tennis",
    "padel": "Padel",
    "badminton": "Badminton",
    "squash": "Squash",
    "handball": "Handball",
    "hockey": "Ice hockey",
    "figure-skating": "Ice skating",
    "floorball": "Floorball",
    "rugby": "Rugby",
    "athletics": "Athletics",
    "swimming": "Swimming",
    "boxing": "Boxing",
    "wrestling": "Wrestling",
    "judo": "Judo",
    "taekwondo": "Taekwondo",
    "karate": "Karate",
    "gymnastics": "Gymnastics",
    "fitness": "Fitness and yoga",
    "chess": "Chess and togyzkumalak",
}


def ensure_taxonomies():
    cities = {
        slug: City.objects.get_or_create(slug=slug, defaults={"name": name})[0]
        for slug, name in CITY_NAMES.items()
    }
    sports = {
        slug: Sport.objects.get_or_create(slug=slug, defaults={"name": name})[0]
        for slug, name in SPORT_NAMES.items()
    }
    return cities, sports


def home_city():
    """Oyna runs in Almaty only; records that need a city get this one."""
    return City.objects.get_or_create(slug="almaty", defaults={"name": CITY_NAMES["almaty"]})[0]
