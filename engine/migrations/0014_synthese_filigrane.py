from django.db import migrations, models


class Migration(migrations.Migration):
    """Synthèses rédigées : filigrane modifiable de l'épreuve de brouillon (texte libre, activable). Que des ajouts de colonnes avec valeur par défaut :
    les synthèses existantes gardent le filigrane « BROUILLON »."""

    dependencies = [("engine", "0013_dashboard_bi_image_fond_couleur_texte")]

    operations = [
        migrations.AddField(model_name="syntheseredigee", name="filigrane", field=models.CharField(blank=True, default="", max_length=30)),
        migrations.AddField(model_name="syntheseredigee", name="filigrane_actif", field=models.BooleanField(default=True)),
    ]
