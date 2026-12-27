from datetime import time
from decimal import Decimal
from re import fullmatch

from django.conf import settings
from django.core.exceptions import ValidationError
from rest_framework import serializers

from apps.accounts.serializers import StrictSerializer
from apps.operations.ratings import rating_data

from .models import GAME_FORMATS, City, Facility, FieldType, Sport, Surface, local_photo
from .schedule import local_today, working_hours
from .sport_rules import FORMAT_SPORTS, TEAM_SPORTS


def safe_photos(facility):
    for photo in facility.photos.all():
        try:
            local_photo(photo.url)
        except ValidationError:
            continue
        yield photo


class CitySerializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = ("slug", "name")


class SportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Sport
        fields = ("slug", "name")


class FacilitySerializer(serializers.ModelSerializer):
    city = CitySerializer(read_only=True)
    sports = SportSerializer(many=True, read_only=True)
    cover_photo_url = serializers.SerializerMethodField()
    online_booking = serializers.SerializerMethodField()
    latitude = serializers.DecimalField(max_digits=8, decimal_places=6, coerce_to_string=False)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6, coerce_to_string=False)

    def get_cover_photo_url(self, facility):
        return next((photo.url for photo in safe_photos(facility)), None)

    def get_online_booking(self, facility):
        return settings.DEMO_BOOKING or facility.owner_id is not None

    def to_representation(self, facility):
        data = super().to_representation(facility)
        demo_listing = settings.DEMO_BOOKING and facility.owner_id is None
        data["demo_booking"] = settings.DEMO_BOOKING
        data["has_operator"] = facility.owner_id is not None
        # Only the public catalog counts reviews.
        if hasattr(facility, "review_count"):
            data["rating"] = rating_data(facility)
        # A directory venue keeps the label until its manager sets another price than the placeholder.
        unpriced = demo_listing and facility.hourly_price_kzt is None
        data["demo_price"] = unpriced or (
            settings.DEMO_BOOKING and facility.source_slug is not None
            and facility.hourly_price_kzt == settings.DEMO_HOURLY_PRICE_KZT
        )
        if unpriced:
            data["hourly_price_kzt"] = settings.DEMO_HOURLY_PRICE_KZT
        if demo_listing and "opens_at" in data:
            opens_at, closes_at = working_hours(facility)
            data["opens_at"], data["closes_at"] = f"{opens_at:%H:%M}", f"{closes_at:%H:%M}"
        return data

    class Meta:
        model = Facility
        fields = (
            "id",
            "name",
            "city",
            "sports",
            "address",
            "hourly_price_kzt",
            "cover_photo_url",
            "is_sample",
            "online_booking",
            "latitude",
            "longitude",
        )


class CatalogDate(serializers.DateField):
    def to_internal_value(self, value):
        if not isinstance(value, str) or not fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise serializers.ValidationError("Use the YYYY-MM-DD date format.")
        day = super().to_internal_value(value)
        if day < local_today():
            raise serializers.ValidationError("Choose today or a future date in Almaty.")
        if day.year >= 9999:
            raise serializers.ValidationError("Choose an earlier date.")
        return day


class CatalogQuery(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=120, allow_blank=True)
    city = serializers.SlugField(required=False, max_length=50)
    sport = serializers.SlugField(required=False, max_length=50)
    game_format = serializers.ChoiceField(choices=GAME_FORMATS, required=False)
    min_price_kzt = serializers.IntegerField(required=False, min_value=0, max_value=2**31 - 1)
    max_price_kzt = serializers.IntegerField(required=False, min_value=0, max_value=2**31 - 1)
    date = CatalogDate(required=False)
    available = serializers.ChoiceField(choices=("true", "false"), required=False)
    listing = serializers.ChoiceField(choices=("real", "sample", "online"), required=False)
    located = serializers.BooleanField(required=False)
    sort = serializers.ChoiceField(
        choices=("recommended", "price_asc", "price_desc", "name"), default="recommended"
    )

    def validate(self, attrs):
        if attrs.get("min_price_kzt", 0) > attrs.get("max_price_kzt", 2**31 - 1):
            raise serializers.ValidationError(
                {"max_price_kzt": ["Maximum price must be at least the minimum."]}
            )
        if "available" in attrs and "date" not in attrs:
            raise serializers.ValidationError({"date": ["Choose a date to filter by availability."]})
        return attrs


class CalendarQuery(serializers.Serializer):
    date = CatalogDate()


class WriteDateTime(serializers.DateTimeField):
    def enforce_timezone(self, value):
        from datetime import timezone

        if value.tzinfo is None or value.utcoffset() is None:
            raise serializers.ValidationError("Include an explicit timezone offset.")
        if value.second or value.microsecond:
            raise serializers.ValidationError("Use whole minutes.")
        return value.astimezone(timezone.utc)


class SlotInput(StrictSerializer):
    starts_at = WriteDateTime()
    ends_at = WriteDateTime()
    price_override_kzt = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=2**31 - 1
    )
    is_published = serializers.BooleanField(required=False)


class BlockInput(StrictSerializer):
    starts_at = WriteDateTime()
    ends_at = WriteDateTime()
    slot_id = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=240, default="")


CHARACTERISTICS = (
    "field_type",
    "surface",
    "length_m",
    "width_m",
    "game_formats",
    "max_players",
    "has_changing_rooms",
    "has_showers",
    "has_lighting",
    "has_parking",
)
BOOKING_SETTINGS = ("slot_minutes", "working_days", "closed_dates", "bookings_enabled", "auto_schedule")


class FacilityDetailSerializer(FacilitySerializer):
    photos = serializers.SerializerMethodField()
    opens_at = serializers.TimeField(format="%H:%M", allow_null=True)
    closes_at = serializers.TimeField(format="%H:%M", allow_null=True)

    def get_photos(self, facility):
        return [
            {
                "url": photo.url,
                "alt_text": photo.alt_text,
                "credit": {
                    "author": photo.credit_author,
                    "source_url": photo.credit_source_url,
                    "license": photo.credit_license,
                    "license_url": photo.credit_license_url,
                } if photo.credit_author else None,
            }
            for photo in safe_photos(facility)
        ]

    class Meta(FacilitySerializer.Meta):
        fields = FacilitySerializer.Meta.fields + (
            "description",
            "photos",
            "amenities",
            "opens_at",
            "closes_at",
        ) + CHARACTERISTICS + BOOKING_SETTINGS


class OwnedFacilitySerializer(FacilityDetailSerializer):
    city_id = serializers.IntegerField(read_only=True)
    sport_ids = serializers.SerializerMethodField()

    upcoming_bookings = serializers.SerializerMethodField()
    images = serializers.SerializerMethodField()

    def get_sport_ids(self, facility):
        return [sport.pk for sport in facility.sports.all()]

    def get_upcoming_bookings(self, facility):
        return getattr(facility, "upcoming_bookings", 0)

    def get_images(self, facility):
        # Owners manage photos by id, so they need more than the public gallery.
        return [{"id": photo.pk, "url": photo.url, "alt_text": photo.alt_text} for photo in safe_photos(facility)]

    class Meta(FacilityDetailSerializer.Meta):
        fields = FacilityDetailSerializer.Meta.fields + (
            "city_id",
            "sport_ids",
            "is_active",
            "verification_status",
            "review_reason",
            "upcoming_bookings",
            "images",
        )


class FacilityInput(StrictSerializer):
    name = serializers.CharField(max_length=120)
    address = serializers.CharField(max_length=200)
    description = serializers.CharField(max_length=5000, allow_blank=True, required=False)
    # Oyna runs in Almaty only, so a new venue gets it without asking.
    city_id = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), source="city", required=False)
    sport_ids = serializers.PrimaryKeyRelatedField(
        queryset=Sport.objects.all(), source="sports", many=True, allow_empty=False
    )
    hourly_price_kzt = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    amenities = serializers.ListField(
        child=serializers.CharField(max_length=50), max_length=12, required=False
    )
    latitude = serializers.DecimalField(
        max_digits=8,
        decimal_places=6,
        min_value=Decimal("-90"),
        max_value=Decimal("90"),
        allow_null=True,
        required=False,
    )
    longitude = serializers.DecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=Decimal("-180"),
        max_value=Decimal("180"),
        allow_null=True,
        required=False,
    )
    opens_at = serializers.TimeField(input_formats=["%H:%M"], required=False)
    closes_at = serializers.TimeField(input_formats=["%H:%M"], required=False)
    is_active = serializers.BooleanField(required=False)
    field_type = serializers.ChoiceField(choices=FieldType.values, required=False, allow_blank=True)
    surface = serializers.ChoiceField(choices=Surface.values, required=False, allow_blank=True)
    length_m = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=300)
    width_m = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=200)
    game_formats = serializers.ListField(
        child=serializers.ChoiceField(choices=GAME_FORMATS), max_length=len(GAME_FORMATS), required=False
    )
    max_players = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=200)
    has_changing_rooms = serializers.BooleanField(required=False)
    has_showers = serializers.BooleanField(required=False)
    has_lighting = serializers.BooleanField(required=False)
    has_parking = serializers.BooleanField(required=False)
    slot_minutes = serializers.ChoiceField(choices=(30, 60, 90, 120), required=False)
    working_days = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), max_length=7, required=False
    )
    closed_dates = serializers.ListField(child=serializers.DateField(), max_length=100, required=False)
    bookings_enabled = serializers.BooleanField(required=False)
    auto_schedule = serializers.BooleanField(required=False)

    def validate_game_formats(self, value):
        return [item for item in GAME_FORMATS if item in value]

    def validate_working_days(self, value):
        return sorted(set(value))

    def validate_closed_dates(self, value):
        return sorted({day.isoformat() for day in value})

    def validate(self, attrs):
        def value(field, default=None):
            return attrs.get(field, getattr(self.instance, field, default))

        if (value("latitude") is None) != (value("longitude") is None):
            raise serializers.ValidationError({"latitude": ["Enter both coordinates or leave both blank."]})
        if value("opens_at", time(9)) >= value("closes_at", time(22)):
            raise serializers.ValidationError(
                {"closes_at": ["Closing time must be later than opening time."]}
            )
        if "sports" in attrs and len(set(attrs["sports"])) != len(attrs["sports"]):
            raise serializers.ValidationError({"sport_ids": ["Select each sport only once."]})
        # Formats such as 5v5 describe football pitches only.
        sports = attrs.get("sports") or (self.instance.sports.all() if self.instance else [])
        if value("game_formats") and not any(sport.slug in FORMAT_SPORTS for sport in sports):
            attrs["game_formats"] = []
        return attrs


class ReviewInput(StrictSerializer):
    decision = serializers.ChoiceField(choices=("APPROVED", "REJECTED"))
    reason = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")
    revision = serializers.IntegerField(min_value=0, required=False)

    def validate(self, attrs):
        if attrs["decision"] == "REJECTED" and not attrs["reason"]:
            raise serializers.ValidationError({"reason": ["Give a reason for rejecting this record."]})
        return attrs


class CityLookupSerializer(CitySerializer):
    class Meta(CitySerializer.Meta):
        fields = ("id",) + CitySerializer.Meta.fields


class SportLookupSerializer(SportSerializer):
    team_sport = serializers.SerializerMethodField()
    has_formats = serializers.SerializerMethodField()

    def get_team_sport(self, sport):
        return sport.slug in TEAM_SPORTS

    def get_has_formats(self, sport):
        return sport.slug in FORMAT_SPORTS

    class Meta(SportSerializer.Meta):
        fields = ("id",) + SportSerializer.Meta.fields + ("team_sport", "has_formats")
