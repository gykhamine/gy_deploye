import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Synthèses rédigées : contrôle du document (référence, version, classification, diffusion, historique, circuit de relecture / approbation,
    code de vérification du QR). Que des ajouts de colonnes avec valeur par défaut : aucune donnée existante n'est touchée."""

    dependencies = [("engine", "0011_timeout_execution_1000")]

    operations = [
        migrations.AddField(model_name="syntheseredigee", name="reference", field=models.CharField(blank=True, default="", max_length=60)),
        migrations.AddField(model_name="syntheseredigee", name="version", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="syntheseredigee", name="classification", field=models.CharField(
            choices=[("public", "Public"), ("interne", "Interne"), ("confidentiel", "Confidentiel"), ("restreint", "Restreint")],
            default="interne", max_length=12)),
        migrations.AddField(model_name="syntheseredigee", name="diffusion", field=models.CharField(blank=True, default="", max_length=300)),
        migrations.AddField(model_name="syntheseredigee", name="historique", field=models.JSONField(blank=True, default=list)),
        migrations.AddField(model_name="syntheseredigee", name="relecteur", field=models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="syntheses_relues", to="engine.membreentreprise")),
        migrations.AddField(model_name="syntheseredigee", name="relu_le", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="syntheseredigee", name="approbateur", field=models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="syntheses_approuvees", to="engine.membreentreprise")),
        migrations.AddField(model_name="syntheseredigee", name="approuvee_le", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="syntheseredigee", name="code_verification", field=models.CharField(blank=True, max_length=32, null=True, unique=True)),
    ]
