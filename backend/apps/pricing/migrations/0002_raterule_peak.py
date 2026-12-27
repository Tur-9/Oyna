from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("pricing", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="raterule",
            name="peak",
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
