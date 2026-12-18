from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [("engine", "0019_table_actif_dans_groupe")]

    operations = [
        migrations.AddField(
            model_name="tabledynamique",
            name="tache_declenchee",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="tables_declencheuses", to="engine.tacheplanifiee"),
        ),
    ]
