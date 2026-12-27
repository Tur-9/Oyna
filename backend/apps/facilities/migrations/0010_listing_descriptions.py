from django.db import migrations

from apps.facilities.catalog_cache import invalidate_catalog
from apps.facilities.listing_texts import LISTING_TEXTS


def fill(apps, schema_editor):
    """Fill the listings already in the database; anything an owner or admin wrote stays."""
    venues = apps.get_model("facilities", "Facility").objects.using(schema_editor.connection.alias)
    for slug, (description, formats) in LISTING_TEXTS.items():
        venues.filter(source_slug=slug, description="").update(description=description)
        if formats:
            venues.filter(source_slug=slug, game_formats=[]).update(game_formats=list(formats))
    invalidate_catalog(using=schema_editor.connection.alias)


class Migration(migrations.Migration):
    dependencies = [("facilities", "0009_tournament_claims_without_slot")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
