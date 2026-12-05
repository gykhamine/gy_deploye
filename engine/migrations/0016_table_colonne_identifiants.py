from django.db import migrations, models


class Migration(migrations.Migration):
    """Colonne des identifiants d'entités désignée par l'analyste (analyses exploratoires) : un texte court, vide par défaut = table ordinaire."""

    dependencies = [("engine", "0015_synthese_fiche_perso")]

    operations = [
        migrations.AddField(model_name="tabledynamique", name="colonne_identifiants", field=models.CharField(blank=True, default="", max_length=100)),
    ]
