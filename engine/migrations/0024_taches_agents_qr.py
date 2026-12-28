from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [("engine", "0023_taches_partagees")]

    operations = [
        migrations.AddField(model_name="tacheplanifiee", name="agents_interdits", field=models.JSONField(blank=True, default=list)),
        migrations.AddField(
            model_name="enregistrement",
            name="tache_qr",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="individus_qr", to="engine.tacheplanifiee"),
        ),
    ]
