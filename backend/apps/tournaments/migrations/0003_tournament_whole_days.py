import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tournaments", "0002_tournament_facility")]

    operations = [
        migrations.RemoveField(model_name="tournament", name="slot"),
        migrations.AlterField(
            model_name="tournament",
            name="facility",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="facilities.facility"),
        ),
    ]
