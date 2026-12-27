"""Demo peak price on half of the Almaty directory venues, added once. Their owners can change it."""

from django.db import migrations

# The football fields of the directory that show a peak price; the other venues keep one price all day.
VENUES = (
    "kaysar-arena", "olzha-turan", "ks42-arena", "olzha-spartak",
    "abb-arena", "zhas-kyran", "merey-football", "almaty-central-stadium",
)


def add_peak_prices(apps, schema_editor):
    Facility = apps.get_model("facilities", "Facility")
    RateRule = apps.get_model("pricing", "RateRule")
    # A venue with any rule of its own is left as its owner set it.
    venues = Facility.objects.filter(source_slug__in=VENUES, owner__isnull=False, rates__isnull=True)
    RateRule.objects.bulk_create(
        RateRule(
            facility=venue, label="Peak hours", weekday=weekday, start_minute=17 * 60, end_minute=22 * 60,
            hourly_price_kzt=12000, priority=20, peak=True,
        )
        for venue in venues
        for weekday in range(7)
    )


class Migration(migrations.Migration):
    dependencies = [("pricing", "0002_raterule_peak"), ("facilities", "0010_listing_descriptions")]

    operations = [migrations.RunPython(add_peak_prices, migrations.RunPython.noop)]
