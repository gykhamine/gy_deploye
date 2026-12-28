"""ACTION PAR ALERTE, POUR TOUTES LES PAGES : l'administrateur ou l'agent choisit, pour chaque type d'alerte d'une page, la tâche (page Tâches) lancée à chaque émission.

Même mécanique que la tâche d'un formulaire (TableDynamique.tache_declenchee), d'un KPI (IndicateurKPI.tache_alerte) et d'une alerte SIEM
(siem_actions.py) — étendue ici aux autres pages qui émettent des alertes. Réglage : modèle ActionAlerte (une ligne par entreprise, source, type
d'alerte et, facultativement, table : une ligne propre à une table l'emporte sur la ligne générale de la source). Lancement :
declencheurs.declencher_depuis_alerte, appelé par declencher() ci-dessous au moment même où l'alerte est émise (jamais bloquant).

CATALOGUE : source -> types d'alertes. « par_table » = le réglage peut être propre à une table (alertes liées à une table de données).
Choix volontaire : AUCUNE action sur l'échec d'une tâche (une tâche en échec relançant une tâche pourrait boucler).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

CATALOGUE = {
    # Page géolocalisations : tous les types d'alertes du moteur (geospatial.py), gravité « info » comprise.
    "geo": {"par_table": True, "types": (
        "rencontre", "collision_prevue", "saut_position", "position_manquante", "immobile", "concentration",
        "positions_distinctes", "suite_incoherente", "source_ignoree", "date_manquante", "axe_par_lignes")},
    "vision": {"par_table": True, "types": ("vision_info", "vision_alerte", "vision_critique")},
    "tables": {"par_table": True, "types": ("seuil_lignes_alerte", "seuil_lignes_plafond")},
    # Recherche par QR code (cartes, produits) : une correspondance trouvée en base (api_qrcode_rechercher).
    "qrcode": {"par_table": True, "types": ("correspondance",)},
    "agenda": {"par_table": False, "types": ("agenda_retard",)},
    # Finances : chaque mouvement du journal du wallet (voir finances_signaux.py). sortie_especes existait déjà, il garde son nom.
    "finances": {"par_table": False, "types": (
        "sortie_especes", "entree_especes", "transfert_interne", "service_paye", "commission", "remise_especes", "avance_especes")},
    "recommandation": {"par_table": False, "types": ("recommandation_urgente",)},
    "depots": {"par_table": False, "types": ("montant_invalide", "montant_superieur", "confirme_apres_echec")},
    # Messagerie : chaque signal entrant (voir messagerie_signaux.py ; aucun délai de repos, les signaux arrivés pendant l'exécution partent ensemble ensuite).
    "messagerie": {"par_table": False, "types": (
        "message_recu", "fichier_recu", "appel_entrant", "structure_recue", "message_transfere", "reaction_message", "avis_message",
        "chatbot_intervention", "chatbot_indisponible", "publicite_reaction")},
}


def source_valide(source: str) -> bool:
    return source in CATALOGUE


def type_valide(source: str, type_alerte: str) -> bool:
    return source in CATALOGUE and type_alerte in CATALOGUE[source]["types"]


def tache_pour(entreprise_id, source: str, type_alerte: str, table_id=None):
    """Tâche choisie pour cette alerte : celle de la table si elle existe, sinon celle de la source (table vide) ; None si aucune."""
    from .models import ActionAlerte
    lignes = list(ActionAlerte.objects.filter(entreprise_id=entreprise_id, source=source, type_alerte=type_alerte)
                  .filter(table_id__in=[table_id, None] if table_id else [None]).select_related("tache"))
    lignes.sort(key=lambda a: 0 if a.table_id else 1)
    return lignes[0].tache if lignes else None


def reglages(entreprise_id, source: str, table_id=None) -> dict:
    """{type d'alerte: id de la tâche} pour la source ; avec `table_id` : la ligne de la table, à défaut celle de la source."""
    from .models import ActionAlerte
    sortie: dict = {}
    for a in ActionAlerte.objects.filter(entreprise_id=entreprise_id, source=source).order_by("table_id"):   # table vide (NULL) d'abord
        if a.table_id is None or (table_id and a.table_id == int(table_id)):
            sortie[a.type_alerte] = a.tache_id
    return sortie


def reglages_exacts(entreprise_id, source: str, table_id=None) -> dict:
    """{type d'alerte: id de la tâche} des seules lignes de CETTE portée : la table `table_id`, ou le général de la source (table_id vide)."""
    from .models import ActionAlerte
    return {a.type_alerte: a.tache_id for a in ActionAlerte.objects.filter(entreprise_id=entreprise_id, source=source, table_id=table_id)}


def definir(entreprise, source: str, type_alerte: str, tache, table=None) -> None:
    """Choisit (ou retire, `tache` = None) la tâche lancée pour ce type d'alerte ; `table` vide = général à la source."""
    from .models import ActionAlerte
    filtre = {"entreprise": entreprise, "source": source, "type_alerte": type_alerte, "table": table}
    if tache is None:
        ActionAlerte.objects.filter(**filtre).delete()
        return
    ActionAlerte.objects.update_or_create(**filtre, defaults={"tache": tache})


def declencher(entreprise_id, source: str, type_alerte: str, table_id=None, contexte=None) -> bool:
    """Lance la tâche choisie pour cette alerte, si elle existe. Appelé là où l'alerte est émise ; ne lève jamais. True si une tâche a été demandée."""
    try:
        if not type_valide(source, type_alerte) or not entreprise_id:
            return False
        from . import declencheurs
        return bool(declencheurs.declencher_depuis_alerte(entreprise_id, source, type_alerte, table_id, contexte))
    except Exception:
        logger.exception("alerte -> tâche : %s/%s", source, type_alerte)
        return False
