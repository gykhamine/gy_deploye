from django.db import migrations, models


class Migration(migrations.Migration):
    """Tableaux de bord BI : image de fond du canevas (+ son ajustement) et couleur du texte des KPI / zones de texte libres.
    Que des ajouts de colonnes avec valeur par défaut : aucune donnée existante n'est touchée."""

    dependencies = [("engine", "0012_synthese_controle_document")]

    operations = [
        migrations.AddField(model_name="tableaubordbi", name="image_fond", field=models.TextField(blank=True, default="")),
        migrations.AddField(model_name="tableaubordbi", name="fond_ajustement", field=models.CharField(blank=True, default="remplir", max_length=10)),
        migrations.AddField(model_name="widgetgraphiquebi", name="couleur_texte", field=models.CharField(blank=True, default="", max_length=9)),
    ]
