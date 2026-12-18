"""Partage de LIGNES et de CELLULES entre tables : une seule implémentation, utilisée par l'éditeur (api_partage_ligne,
api_partage_cellule) et par le blueprint. Les groupes (GroupePartageLigne / GroupePartageCellule) sont fusionnés comme pour les colonnes."""
from django.db.models import Q

from .i18n import t
from .models import (CellulePartagee, GroupePartageCellule, GroupePartageLigne, LignePartagee, TableDynamique)

TYPES_NON_PARTAGEABLES = {"constante", "horodatage", "id_client"}


def _fusionner(modele_groupe, modele_membre, entreprise, existants):
    """Groupe canonique = le premier déjà présent (ou un nouveau) ; les autres groupes y sont absorbés."""
    groupe = existants[0] if existants else modele_groupe.objects.create(entreprise=entreprise)
    for autre in {g.id for g in existants if g.id != groupe.id}:
        modele_membre.objects.filter(groupe_id=autre).update(groupe_id=groupe.id)
        modele_groupe.objects.filter(id=autre).delete()
    return groupe


def _dissoudre(groupe, membres):
    """Un groupe qui n'a plus qu'un membre n'a plus de sens : il disparaît."""
    if membres.count() <= 1:
        membres.all().delete()
        groupe.delete()


def relier_lignes(entreprise, lignes):
    """Relie toutes ces lignes (Enregistrement) en un seul groupe."""
    membres = {m.enregistrement_id: m for m in LignePartagee.objects.filter(enregistrement__in=lignes).select_related("groupe")}
    groupe = _fusionner(GroupePartageLigne, LignePartagee, entreprise, [membres[e.id].groupe for e in lignes if e.id in membres])
    for e in lignes:
        LignePartagee.objects.get_or_create(groupe=groupe, enregistrement=e)


def retirer_ligne(enregistrement):
    membre = LignePartagee.objects.filter(enregistrement=enregistrement).select_related("groupe").first()
    if membre:
        groupe = membre.groupe
        membre.delete()
        _dissoudre(groupe, groupe.lignes)


def relier_cellules(entreprise, cellules):
    """Relie toutes ces cellules [(Enregistrement, ChampDynamique), ...] en un seul groupe. Renvoie le message d'erreur si le lien est refusé, sinon None."""
    if any(c.type_champ in TYPES_NON_PARTAGEABLES for _l, c in cellules):
        return t("engine/views/_part_010.py:g:70:44")
    membres = {}
    for ligne, champ in cellules:
        m = CellulePartagee.objects.filter(enregistrement=ligne, champ=champ).select_related("groupe").first()
        if m:
            membres[(ligne.id, champ.id)] = m
    existants = [membres[(l.id, c.id)].groupe for l, c in cellules if (l.id, c.id) in membres]
    # Tables que ce lien réunirait (toutes les cellules + les groupes de cellules existants qu'il fusionne)
    from .views import _erreur_partage_meme_groupe
    liees = TableDynamique.objects.filter(Q(id__in=[c.table_id for _l, c in cellules])
                                          | Q(champs__partages_cellule__groupe_id__in=[g.id for g in existants])).distinct()
    erreur = _erreur_partage_meme_groupe(liees)
    if erreur:
        return erreur
    groupe = _fusionner(GroupePartageCellule, CellulePartagee, entreprise, existants)
    for ligne, champ in cellules:
        CellulePartagee.objects.get_or_create(groupe=groupe, enregistrement=ligne, champ=champ)
    return None


def retirer_cellule(enregistrement, champ):
    membre = CellulePartagee.objects.filter(enregistrement=enregistrement, champ=champ).select_related("groupe").first()
    if membre:
        groupe = membre.groupe
        membre.delete()
        _dissoudre(groupe, groupe.cellules)
