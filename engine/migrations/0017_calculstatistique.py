import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Calculs de la page Statistiques (tests d'hypothèse, probabilités) conservés pour le catalogue des synthèses."""

    dependencies = [("engine", "0016_table_colonne_identifiants")]

    operations = [
        migrations.CreateModel(
            name="CalculStatistique",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("genre", models.CharField(max_length=12)),
                ("saisie", models.JSONField(blank=True, default=dict)),
                ("resultat", models.JSONField(blank=True, default=dict)),
                ("empreinte", models.CharField(max_length=64)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("auteur", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="calculs_statistiques", to="engine.membreentreprise")),
                ("entreprise", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="calculs_statistiques", to="engine.entreprise")),
                ("table", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="calculs_statistiques", to="engine.tabledynamique")),
            ],
            options={"ordering": ["-id"]},
        ),
    ]
