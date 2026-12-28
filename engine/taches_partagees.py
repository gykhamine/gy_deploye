"""PORTÉE DES TÂCHES : le super-administrateur choisit à quelle entreprise, ou à quelles entreprises, appartient une tâche.

Chaque entreprise concernée a sa propre ligne TachePlanifiee (même `partage`) : la DÉFINITION (nom, instructions, script, planification,
déclencheur) est commune ; statut, résultats, pause, dates d'exécution et agents interdits restent propres à chaque entreprise.
Dans le script, l'entreprise courante est la variable ENTREPRISE_ID (voir agent.executer_tache) : jamais un identifiant écrit en dur.
"""
import logging
import os
import re
import uuid

logger = logging.getLogger("engine.taches_partagees")

DEFINITION = ("nom", "instructions", "modifie_manuellement", "intervalle_type", "intervalle_valeur", "utilisateur_id")
_ID_EN_DUR = re.compile(r"(?:entreprise(?:_id|__id|__pk)?\s*(?:=|==)\s*|Entreprise\.objects\.get\(\s*(?:id|pk)\s*=\s*)(\d+)")


def id_en_dur(code, entreprise_id):
    """True si le script désigne en dur une AUTRE entreprise que celle pour laquelle il va tourner."""
    return any(int(n) != int(entreprise_id) for n in _ID_EN_DUR.findall(code or ""))


def _declencheur(source, entreprise):
    """Déclencheur transposé dans `entreprise` : table, colonne et KPI retrouvés PAR LEUR NOM. Cible introuvable : aucun déclenchement
    automatique (jamais un élargissement à « toutes les tables ») ; la tâche reste utilisable à la main."""
    from .models import ChampDynamique, IndicateurKPI, TableDynamique
    aucun = {"mode_declenchement": source.mode_declenchement, "condition_categorie": "", "condition_table": None, "condition_parametres": {}}
    params = dict(source.condition_parametres or {})
    table = None
    if source.condition_table_id:
        table = TableDynamique.objects.filter(entreprise=entreprise, nom=source.condition_table.nom).first()
        if table is None:
            return aucun
    if params.get("champ_id"):
        champ = ChampDynamique.objects.filter(id=params["champ_id"]).select_related("table").first()
        local = champ and ChampDynamique.objects.filter(table__entreprise=entreprise, table__nom=champ.table.nom, nom=champ.nom).first()
        if not local:
            return aucun
        params["champ_id"] = local.id
    if params.get("kpi_id"):
        kpi = IndicateurKPI.objects.filter(id=params["kpi_id"]).select_related("table_source").first()
        local = kpi and IndicateurKPI.objects.filter(entreprise=entreprise, nom=kpi.nom, table_source__nom=kpi.table_source.nom).first()
        if not local:
            return aucun
        params["kpi_id"] = local.id
    return {"mode_declenchement": source.mode_declenchement, "condition_categorie": source.condition_categorie,
            "condition_table": table, "condition_parametres": params}


def _copier(source, entreprise, declencheur):
    from .models import TachePlanifiee
    copie = TachePlanifiee.objects.filter(partage=source.partage, entreprise=entreprise).first()
    nouvelle = copie is None
    if nouvelle:
        copie = TachePlanifiee(partage=source.partage, entreprise=entreprise, actif=source.actif)
    for champ in DEFINITION:
        setattr(copie, champ, getattr(source, champ))
    if nouvelle or copie.script_genere != source.script_genere:
        copie.script_genere = source.script_genere
        copie.fichier_script = ""   # réécrit depuis la base à l'exécution
        copie.statut = "script_genere" if source.script_genere else "en_attente"
        copie.erreur = ""
    if nouvelle or declencheur:
        for champ, valeur in _declencheur(source, entreprise).items():
            setattr(copie, champ, valeur)
    copie.save()


def diffuser(tache, declencheur=False):
    """Reporte la définition de `tache` dans les entreprises qui l'ont. Sans effet sur une tâche non partagée.
    declencheur=True : reporte aussi le déclencheur (à sa modification seulement)."""
    from .models import Entreprise
    if not tache.partage:
        return
    for entreprise in Entreprise.objects.filter(saison_de__isnull=True, id__in=entreprises_de(tache) - {tache.entreprise_id}):
        try:
            _copier(tache, entreprise, declencheur)
        except Exception:
            logger.exception("tâche %s non diffusée à l'entreprise %s", tache.id, entreprise.id)


def affecter(tache, ids):
    """Le super-administrateur fixe les entreprises auxquelles la tâche appartient : copiée dans celles-là, retirée des autres."""
    from .models import Entreprise, TachePlanifiee
    voulues = {int(i) for i in ids}
    if not tache.partage:
        tache.partage = uuid.uuid4()
        tache.save(update_fields=["partage"])
    lignes = list(TachePlanifiee.objects.filter(partage=tache.partage))
    presentes = {x.entreprise_id for x in lignes}
    for entreprise in Entreprise.objects.filter(saison_de__isnull=True, id__in=voulues - presentes):
        _copier(tache, entreprise, True)
    for ligne in lignes:
        if ligne.entreprise_id not in voulues:
            _effacer(ligne)


def entreprises_de(tache):
    from .models import TachePlanifiee
    if not tache.partage:
        return {tache.entreprise_id}
    return set(TachePlanifiee.objects.filter(partage=tache.partage).values_list("entreprise_id", flat=True))


def _effacer(ligne):
    if ligne.fichier_script and os.path.exists(ligne.fichier_script):
        try:
            os.remove(ligne.fichier_script)
        except OSError:
            pass
    ligne.delete()


def supprimer(tache):
    """Supprime la tâche (et, si elle est partagée, toutes ses copies) avec les scripts sur disque."""
    from .models import TachePlanifiee
    for ligne in (list(TachePlanifiee.objects.filter(partage=tache.partage)) if tache.partage else [tache]):
        _effacer(ligne)
