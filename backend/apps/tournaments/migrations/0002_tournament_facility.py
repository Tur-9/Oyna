import django.db.models.deletion
from django.db import migrations, models


def copy_venue(apps, schema_editor):
    Tournament = apps.get_model("tournaments", "Tournament")
    Slot = apps.get_model("facilities", "Slot")
    venue = Slot.objects.filter(pk=models.OuterRef("slot_id")).values("facility_id")[:1]
    Tournament.objects.update(facility=models.Subquery(venue))


class Migration(migrations.Migration):
    dependencies = [("facilities", "0008_listing_managers"), ("tournaments", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="tournament",
            name="facility",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT, to="facilities.facility"
            ),
        ),
        migrations.RunPython(copy_venue, migrations.RunPython.noop),
    ]
