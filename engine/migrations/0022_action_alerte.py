from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [("engine", "0021_kpi_taches_declenchees")]

    operations = [
        migrations.CreateModel(
            name="ActionAlerte",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source", models.CharField(max_length=30)),
                ("type_alerte", models.CharField(max_length=60)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("entreprise", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="actions_alertes", to="engine.entreprise")),
                ("table", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="actions_alertes", to="engine.tabledynamique")),
                ("tache", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="actions_alertes", to="engine.tacheplanifiee")),
            ],
            options={
                "unique_together": {("entreprise", "source", "type_alerte", "table")},
                "indexes": [models.Index(fields=["entreprise", "source", "type_alerte"], name="engine_actal_ent_src_typ_idx")],
            },
        ),
    ]
