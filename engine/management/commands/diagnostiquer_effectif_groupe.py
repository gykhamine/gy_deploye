"""Diagnostic : où se perdent des lignes entre la base et les statistiques d'un groupe de tables ?

Usage :  python manage.py diagnostiquer_effectif_groupe <id_d_une_partie_du_groupe>

Compte les lignes ETAPE PAR ETAPE : base (EAV) par partie -> fichier Parquet par partie -> table assemblée du groupe ->
lignes écartées (liste noire, partie « dénaturée ») -> table de calcul des statistiques -> effectif réel (non vide) de chaque colonne.
Ne modifie rien (lecture seule, aucun fichier Parquet n'est écrit)."""
from django.core.management.base import BaseCommand, CommandError

from engine import parquet_store, statistiques_donnees as donnees
from engine.models import Enregistrement, TableDynamique


class Command(BaseCommand):
    help = "Compte les lignes d'un groupe de tables à chaque étape (base, Parquet, assemblage, statistiques)."

    def add_arguments(self, parser):
        parser.add_argument("table_id", type=int)

    def handle(self, *args, **opts):
        try:
            table = TableDynamique.objects.get(pk=opts["table_id"])
        except TableDynamique.DoesNotExist:
            raise CommandError("Table introuvable.")
        p = self.stdout.write
        parties = list(table.groupe.tables.order_by("partie_index", "id")) if table.groupe_id else [table]
        p(f"Table {table.pk} « {table.nom} » — groupe : {table.groupe.nom if table.groupe_id else 'aucun'} — {len(parties)} partie(s)\n")

        p("1) Base (EAV) et fichier Parquet, partie par partie")
        total_base = total_pq = 0
        for t in parties:
            n_base = Enregistrement.objects.filter(table=t).count()
            noires = Enregistrement.objects.filter(table=t, liste_noire=True).count()
            try:
                n_pq = len(parquet_store._frame_a_jour(t, ecrire=False))
            except Exception as e:   # noqa: BLE001
                n_pq = f"ERREUR {e!r}"
            p(f"   partie {t.partie_index} (id {t.pk}, « {t.nom} ») : base={n_base}  parquet={n_pq}  liste_noire={noires}  dénaturée={t.denaturee}  nosql={t.est_nosql}")
            total_base += n_base
            total_pq += n_pq if isinstance(n_pq, int) else 0
        p(f"   TOTAL base={total_base}  parquet={total_pq}\n")

        p("2) Table assemblée du groupe (ce que lisent les analyses)")
        df = parquet_store.donnees_analytiques(table, ecrire=False, identifiants=True)
        p(f"   lignes lues = {len(df)}  (parties dénaturées exclues, liste noire retirée)")
        ids_noirs = parquet_store.ids_liste_noire(table)
        p(f"   lignes en liste noire (écartées de toutes les analyses) = {len(ids_noirs)}\n")

        p("3) Table de calcul des statistiques (sans échantillon)")
        memo = donnees.memoire([table], None)
        for c in memo["classes"]:
            p(f"   table de calcul « {', '.join(c['noms'])} » : {len(c['lignes'])} ligne(s) (total lu {c['total']})")
        for a in memo["avertissements"]:
            p(f"   avertissement : {a}")

        p("\n4) Effectif réel par colonne (valeurs NON vides) — c'est le « n » affiché par une analyse sur cette colonne")
        for c in memo["classes"]:
            n = len(c["lignes"])
            for slug, champ in c["champs"].items():
                vus = sum(1 for l in c["lignes"] if l.get(slug) not in (None, ""))
                marque = "   <== beaucoup de valeurs vides" if n and vus < 0.5 * n else ""
                p(f"   {champ.nom} ({slug}) : {vus}/{n}{marque}")
