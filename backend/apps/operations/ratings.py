from django.conf import settings
from django.db.models import Count, Exists, IntegerField, OuterRef, Subquery, Sum
from django.db.models.functions import Coalesce

from .models import DemoReview, Review, ReviewState


def demo_reviews():
    """Made-up reviews exist for the demo site only and disappear from it as soon as it is switched off."""
    shown = settings.DEMO_BOOKING and settings.DEMO_REVIEWS
    return DemoReview.objects.all() if shown else DemoReview.objects.none()


def visible_reviews():
    return Review.objects.filter(state=ReviewState.VISIBLE)


def _total(rows, facility, aggregate):
    grouped = rows.filter(**{facility: OuterRef("pk")}).order_by().values(facility).annotate(value=aggregate)
    return Coalesce(Subquery(grouped.values("value"), output_field=IntegerField()), 0)


def with_rating(facilities):
    real, made_up = "booking__claim__facility", "facility"
    return facilities.annotate(
        review_count=_total(visible_reviews(), real, Count("id")) + _total(demo_reviews(), made_up, Count("id")),
        review_sum=_total(visible_reviews(), real, Sum("rating")) + _total(demo_reviews(), made_up, Sum("rating")),
        has_demo_reviews=Exists(visible_reviews().filter(is_sample=True, **{real: OuterRef("pk")}))
        | Exists(demo_reviews().filter(facility=OuterRef("pk"))),
    )


def rating_data(facility):
    count = getattr(facility, "review_count", 0)
    return {
        "average": round(facility.review_sum / count, 1) if count else None,
        "count": count,
        "demo": bool(count) and facility.has_demo_reviews,
    }
