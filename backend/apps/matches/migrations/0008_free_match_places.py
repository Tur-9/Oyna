from django.db import migrations, models
from django.utils import timezone


def take_unpaid_places(apps, schema_editor):
    """A held place is now a taken one, and the payment it was waiting for is no longer wanted."""
    apps.get_model("matches", "Participation").objects.filter(status="PENDING_PAYMENT").update(status="PAID")
    apps.get_model("matches", "MockPayment").objects.filter(status="PENDING").update(
        status="FAILED", failure_reason="NOT_REQUIRED", settled_at=timezone.now()
    )


class Migration(migrations.Migration):
    dependencies = [("matches", "0007_playergame_host_place_playerseat_place_and_more")]

    operations = [
        migrations.RemoveConstraint(model_name="openmatch", name="match_total_equals_ten_shares"),
        migrations.AlterField(
            model_name="openmatch",
            name="price_per_player_kzt",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name="openmatch",
            constraint=models.CheckConstraint(
                condition=models.Q(("total_price_kzt__gt", 0)), name="match_has_price"
            ),
        ),
        migrations.AlterField(
            model_name="participation",
            name="status",
            field=models.CharField(
                choices=[("PENDING_PAYMENT", "Pending payment"), ("PAID", "Joined"), ("RELEASED", "Released")],
                default="PAID",
                max_length=15,
            ),
        ),
        migrations.RunPython(take_unpaid_places, migrations.RunPython.noop),
    ]
