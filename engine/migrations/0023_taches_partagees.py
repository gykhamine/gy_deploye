from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("engine", "0022_action_alerte")]

    operations = [
        migrations.AddField(
            model_name="tacheplanifiee",
            name="partage",
            field=models.UUIDField(blank=True, db_index=True, editable=False, null=True),
        ),
    ]
