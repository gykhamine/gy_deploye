"""SIGNAUX DES FINANCES -> TÂCHES : chaque mouvement de la comptabilité du wallet peut lancer la tâche choisie (source « finances »).

Un seul point d'entrée pour TOUT ce qui bouge : comptabilite.noter, qui écrit chaque ligne du journal (EcritureWallet). Le signal part APRÈS la
validation de la transaction d'argent (transaction.on_commit) : jamais une tâche lancée pour un mouvement finalement annulé.

  sens « entree »  -> entree_especes    dépôt en espèces, entrée de caisse, dépôt par prestataire
  sens « sortie »  -> sortie_especes    charge, retrait en espèces, retrait par prestataire, salaire
  sens « interne » -> transfert_interne (transfert, paiement depuis la caisse), service_paye, commission, remise_especes, avance_especes

Le script reçoit : ecriture_id, type_ecriture (le type précis de l'écriture), sens, montant, frais, categorie, libelle (le motif), reference,
et les identifiants client_id, agent_id, operateur_id, source_id, destinataire_id. Jamais de nom ni de solde : il les lit par l'agent GY.
Aucun délai de repos, aucune perte, garde-fou contre les boucles : voir signaux_taches.py. Ne lève jamais.
"""
from __future__ import annotations

import logging

from .signaux_taches import signaler as _noyau

logger = logging.getLogger(__name__)

SOURCE = "finances"
_PAR_SENS = {"entree": "entree_especes", "sortie": "sortie_especes"}
_INTERNES = {"transfert": "transfert_interne", "paiement_caisse": "transfert_interne", "service": "service_paye", "commission": "commission",
             "remise_especes": "remise_especes", "avance_especes": "avance_especes"}


def type_signal(type_ecriture: str, sens: str):
    """Type d'alerte (catalogue « finances ») d'une écriture, ou None (ouverture du journal, type interne inconnu)."""
    if type_ecriture == "ouverture":
        return None
    if sens in _PAR_SENS:
        return _PAR_SENS[sens]
    return _INTERNES.get(type_ecriture)


def depuis_ecriture(e) -> bool:
    """Signal d'une écriture du journal qui vient d'être validée (appelé par comptabilite.noter, à la validation de la transaction)."""
    try:
        type_alerte = type_signal(e.type, e.sens)
        if type_alerte is None:
            return False
        return _noyau(e.entreprise_id, SOURCE, type_alerte, {
            "ecriture_id": e.id, "type_ecriture": e.type, "sens": e.sens, "montant": e.montant, "frais": e.frais,
            "categorie": e.categorie, "libelle": e.motif, "reference": e.cle or "", "touche_wallet": bool(e.touche_wallet),
            "client_id": e.client_id, "agent_id": e.agent_responsable_id, "operateur_id": e.operateur_id,
            "source_id": e.membre_source_id, "destinataire_id": e.membre_dest_id})
    except Exception:
        logger.exception("signal finances : écriture %s", getattr(e, "id", None))
        return False
