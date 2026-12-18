from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [("engine", "0020_table_tache_declenchee")]

    operations = [
        migrations.AddField(
            model_name="indicateurkpi",
            name="tache_alerte",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="kpis_alerte", to="engine.tacheplanifiee"),
        ),
        migrations.AddField(
            model_name="indicateurkpi",
            name="tache_objectif",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="kpis_objectif", to="engine.tacheplanifiee"),
        ),
    ]
