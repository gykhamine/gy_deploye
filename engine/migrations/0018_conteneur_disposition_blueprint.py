from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("engine", "0017_calculstatistique")]

    operations = [
        migrations.AddField(
            model_name="conteneurtables",
            name="disposition_blueprint",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
