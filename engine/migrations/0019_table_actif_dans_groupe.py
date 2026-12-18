from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("engine", "0018_conteneur_disposition_blueprint")]

    operations = [
        migrations.AddField(
            model_name="tabledynamique",
            name="actif_dans_groupe",
            field=models.BooleanField(default=True),
        ),
    ]
