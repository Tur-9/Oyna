from django.conf import settings
from django.db.models import Case, Exists, F, Max, Min, OuterRef, Q, Value, When
from django.db.models.functions import Lower
from django.utils import timezone
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.operations.ratings import with_rating
from apps.payments.holds import release_expired_holds

from .autoslots import sync_day, sync_listed_day
from .catalog_cache import CATALOG_TTL, LOOKUP_TTL, cached_list
from .models import City, Facility, FacilitySport, Sport
from .schedule import calendar_data, eligible_slots, free_slots
from .serializers import (
    CalendarQuery,
    CatalogQuery,
    CityLookupSerializer,
    FacilityDetailSerializer,
    FacilitySerializer,
    SportLookupSerializer,
)
from .taxonomy import CITY_NAMES, SPORT_NAMES


class PublicList(ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    cache_ttl = LOOKUP_TTL

    def cacheable(self, request):
        return not request.query_params

    def list(self, request, *args, **kwargs):
        load = super().list
        if not self.cacheable(request):
            return load(request, *args, **kwargs)
        return cached_list(request, self.cache_ttl, lambda: load(request, *args, **kwargs))


class CatalogPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class CityList(PublicList):
    queryset = City.objects.all()
    serializer_class = CityLookupSerializer


class SportList(PublicList):
    def get_queryset(self):
        query = super().get_queryset()
        # The venue search offers only sports that some listed venue can be booked for.
        if self.request.query_params.get("listed") == "true":
            listed = FacilitySport.objects.filter(sport=OuterRef("pk"), facility__in=Facility.objects.catalog())
            query = query.filter(Exists(listed))
        return query

    queryset = Sport.objects.order_by(
        Case(
            *(When(slug=slug, then=Value(position)) for position, slug in enumerate(SPORT_NAMES)),
            default=Value(len(SPORT_NAMES)),
        ),
        "slug",
    )
    serializer_class = SportLookupSerializer


class PriceRange(APIView):
    """The cheapest and dearest hourly price among listed venues: the ends of the price sliders."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(Facility.objects.catalog().aggregate(
            min_price_kzt=Min("hourly_price_kzt"), max_price_kzt=Max("hourly_price_kzt")
        ))


class FacilityList(PublicList):
    queryset = Facility.objects.select_related("city").prefetch_related("sports", "photos")
    serializer_class = FacilitySerializer
    pagination_class = CatalogPagination
    cache_ttl = CATALOG_TTL

    def cacheable(self, request):
        params = request.query_params
        # User-entered text and live availability have higher cardinality or change independently.
        return (
            set(params) <= {"city", "sport", "listing", "located", "sort", "page", "page_size"}
            and all(len(values) == 1 for _, values in params.lists())
            and ("city" not in params or params["city"] in CITY_NAMES)
            and ("sport" not in params or params["sport"] in SPORT_NAMES)
            and params.get("page", "1") in {"1", "2", "3", "4", "5"}
            and ("located" not in params or params["located"] == "true")
            and (
                params.get("page_size", "20") in {"3", "20"}
                or (params.get("located") == "true" and params.get("page_size") == "100")
            )
        )

    def get_queryset(self):
        form = CatalogQuery(data=self.request.query_params.dict())
        form.is_valid(raise_exception=True)
        filters = form.validated_data
        query = with_rating(super().get_queryset().catalog())
        if term := filters.get("q"):
            query = query.filter(Q(name__icontains=term) | Q(address__icontains=term))
        if city := filters.get("city"):
            query = query.filter(city__slug=city)
        if sport := filters.get("sport"):
            query = query.filter(sports__slug=sport)
        if game_format := filters.get("game_format"):
            query = query.filter(game_formats__contains=[game_format])
        if listing := filters.get("listing"):
            # In demo mode every listing takes test bookings, so "online" no longer narrows.
            online = {} if settings.DEMO_BOOKING else {"owner__isnull": False}
            query = query.filter(
                **{"real": {"is_sample": False}, "sample": {"is_sample": True}, "online": online}[listing]
            )
        if filters.get("located"):
            query = query.filter(is_sample=False, latitude__isnull=False, longitude__isnull=False)
        if "min_price_kzt" in filters:
            query = query.filter(hourly_price_kzt__gte=filters["min_price_kzt"])
        if "max_price_kzt" in filters:
            query = query.filter(hourly_price_kzt__lte=filters["max_price_kzt"])
        if day := filters.get("date"):
            sync_listed_day(query, day)
            slots = eligible_slots(OuterRef("pk"), day, timezone.now())
            query = query.filter(Exists(slots), bookings_enabled=True)
            if not settings.DEMO_BOOKING:
                query = query.filter(owner__isnull=False)
            if "available" in filters:
                is_free = Exists(free_slots(slots))
                query = query.filter(is_free if filters["available"] == "true" else ~is_free)
        return query.order_by(
            *{
                "recommended": ("is_sample", "id"),
                "price_asc": (F("hourly_price_kzt").asc(nulls_last=True), "id"),
                "price_desc": (F("hourly_price_kzt").desc(nulls_last=True), "id"),
                "name": (Lower("name"), "id"),
            }[filters["sort"]]
        )


class FacilityDetail(RetrieveAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    queryset = FacilityList.queryset
    serializer_class = FacilityDetailSerializer

    def get_queryset(self):
        return with_rating(super().get_queryset().catalog())


class FacilityAvailability(FacilityDetail):
    queryset = Facility.objects.select_related("city")

    def get_queryset(self):
        return self.queryset.bookable()

    def get(self, request, *args, **kwargs):
        facility = self.get_object()
        form = CalendarQuery(data=request.query_params.dict())
        form.is_valid(raise_exception=True)
        release_expired_holds(facility.pk)
        sync_day(facility.pk, form.validated_data["date"])
        return Response(calendar_data(facility, form.validated_data["date"]))
