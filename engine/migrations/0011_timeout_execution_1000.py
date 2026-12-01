from django.db import migrations, models


def _ancien_defaut_vers_1000(apps, schema_editor):
    """Les tables restées au défaut historique (30 s) passent à 1000 s ; toute valeur choisie à la main est conservée."""
    Table = apps.get_model("engine", "TableDynamique")
    Table.objects.filter(timeout_execution_secondes=30).update(timeout_execution_secondes=1000)


class Migration(migrations.Migration):
    """Délai maximal d'exécution d'un script d'analyse : 1000 s par défaut (au lieu de 30 s)."""

    dependencies = [("engine", "0010_syntheseredigee")]

    operations = [
        migrations.AlterField(
            model_name="tabledynamique",
            name="timeout_execution_secondes",
            field=models.PositiveIntegerField(default=1000, help_text="Maximum time (seconds) allowed for the execution of an analysis script before it is forcibly stopped."),
        ),
        migrations.RunPython(_ancien_defaut_vers_1000, migrations.RunPython.noop),
    ]
