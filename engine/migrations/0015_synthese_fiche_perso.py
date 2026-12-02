from django.db import migrations, models


class Migration(migrations.Migration):
    """Synthèses rédigées : valeurs saisies à la main pour la fiche de contrôle du document (référence, version, date, statut, rédigé / relu / approuvé par).
    Une seule colonne JSON avec valeur par défaut : les synthèses existantes gardent les valeurs automatiques."""

    dependencies = [("engine", "0014_synthese_filigrane")]

    operations = [
        migrations.AddField(model_name="syntheseredigee", name="fiche_perso", field=models.JSONField(blank=True, default=dict)),
    ]
