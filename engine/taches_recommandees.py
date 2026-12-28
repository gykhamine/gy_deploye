"""RECOMMANDATION → TÂCHE : à chaque recommandation correspond, quand elle existe, une tâche déjà créée. Rien n'est lancé ici :
l'utilisateur décide de l'exécuter (views.api_recommandation_lancer).

La correspondance suit les liens déjà posés dans l'application, du plus précis au plus large :
  1. la tâche choisie sur le KPI (alerte, objectif) ou qui le surveille ;
  2. la tâche choisie dans le formulaire de la table, sur ses alertes, ou qui surveille cette table ;
  3. à défaut, une tâche dont le nom ou les instructions citent le nom de la table ou du KPI (mot entier).
Aucune correspondance : aucune tâche proposée (jamais une tâche sans rapport).
"""
import re


def _cite(texte, nom):
    return bool(nom) and len(nom) >= 3 and re.search(rf"(?<!\w){re.escape(nom)}(?!\w)", texte or "", re.IGNORECASE) is not None


def correspondre(cible, taches, tables, kpis, alertes):
    """cible d'une recommandation → tâche ou None.
    taches {id: tâche exécutable} ; tables {id: (nom, tache_formulaire_id)} ; kpis {id: (nom, table_id, [ids choisis])} ;
    alertes [(table_id, tache_id)]."""
    genre, ident = cible.get("type"), cible.get("id")
    kpi = kpis.get(ident) if genre == "kpi" else None
    table_id = ident if genre == "table" else cible.get("table_id") if genre in ("champ", "kpi") else None
    candidats = []
    if kpi:
        candidats += kpi[2]
        candidats += [i for i, x in taches.items() if (x.condition_parametres or {}).get("kpi_id") == ident]
        table_id = table_id or kpi[1]
    if table_id in tables:
        candidats.append(tables[table_id][1])
        candidats += [tache_id for tid, tache_id in alertes if tid == table_id]
        candidats += [i for i, x in taches.items() if x.condition_table_id == table_id]
    for i in candidats:
        if i in taches:
            return taches[i]
    noms = [n for n in (kpi and kpi[0], tables.get(table_id, (None,))[0]) if n]
    for nom in noms:
        for x in taches.values():
            if _cite(f"{x.nom}\n{x.instructions}", nom):
                return x
    return None


def annoter(entreprise, recommandations, utilisateur):
    """Ajoute « tache » {id, nom} aux recommandations qui sont des décisions (les actions gardent leur lancement)."""
    from .models import ActionAlerte, IndicateurKPI, TableDynamique, TachePlanifiee
    taches = {x.id: x for x in TachePlanifiee.objects.filter(
        entreprise=entreprise, actif=True, utilisateur__is_superuser=True, utilisateur__is_active=True).exclude(script_genere="").order_by("id")}
    from .taches_droits import interdite
    taches = {i: x for i, x in taches.items() if not interdite(x, utilisateur, entreprise)}
    if not taches:
        return recommandations
    tables = {i: (nom, tache) for i, nom, tache in TableDynamique.objects.filter(entreprise=entreprise).values_list("id", "nom", "tache_declenchee_id")}
    kpis = {i: (nom, table, [a, o]) for i, nom, table, a, o in IndicateurKPI.objects.filter(entreprise=entreprise).values_list(
        "id", "nom", "table_source_id", "tache_alerte_id", "tache_objectif_id")}
    alertes = list(ActionAlerte.objects.filter(entreprise=entreprise).values_list("table_id", "tache_id"))
    for r in recommandations:
        if r["type"] != "action":
            tache = correspondre(r.get("cible") or {}, taches, tables, kpis, alertes)
            if tache:
                r["tache"] = {"id": tache.id, "nom": tache.nom or f"#{tache.id}"}
    return recommandations
