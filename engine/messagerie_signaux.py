"""SIGNAUX DE LA MESSAGERIE -> TÂCHES : chaque signal entrant de la messagerie peut lancer la tâche choisie (source « messagerie »).

Signaux : message_recu, fichier_recu, appel_entrant, structure_recue, message_transfere, reaction_message, avis_message, chatbot_intervention,
chatbot_indisponible, publicite_reaction. Le script reçoit des IDENTIFIANTS (conversation_id, message_id, expediteur_id…), jamais le contenu des
messages. Aucun délai de repos, aucune perte, garde-fou contre les boucles : voir signaux_taches.py (noyau commun). Ne lève jamais.
"""
from __future__ import annotations

import logging

from .signaux_taches import entrer_tache, sortir_tache, signaler as _noyau   # noqa: F401  (entrer_tache / sortir_tache : compatibilité)

logger = logging.getLogger(__name__)

SOURCE = "messagerie"


def _signaler(entreprise_id, type_alerte, contexte=None) -> bool:
    return _noyau(entreprise_id, SOURCE, type_alerte, contexte)


def signaler(entreprise_id, type_alerte, contexte=None) -> bool:
    return _signaler(entreprise_id, type_alerte, contexte)


# ── Points d'appel de la messagerie ───────────────────────────────────────────────────────────────────

def depuis_message(msg, conv, expediteur, appel=False) -> None:
    """Signal d'un message qui vient d'être enregistré (appelé par messagerie.envoyer). Le message d'appel est signalé par appel_entrant."""
    try:
        if appel:
            return
        if getattr(msg, "auto", False):
            type_alerte = "chatbot_intervention"
        elif getattr(msg, "structure", False):
            type_alerte = "structure_recue"
        elif getattr(msg, "transfere", False):
            type_alerte = "message_transfere"
        elif getattr(msg, "fichier", None):
            type_alerte = "fichier_recu"
        else:
            type_alerte = "message_recu"
        _signaler(conv.entreprise_id, type_alerte, {
            "conversation_id": conv.id, "message_id": msg.id, "expediteur_id": getattr(expediteur, "id", None),
            "type_conversation": conv.type, "longueur": len(msg.texte or ""), "fichier": bool(getattr(msg, "fichier", None)),
            "reponse": bool(getattr(msg, "reponse_a_id", None))})
    except Exception:
        logger.exception("signal messagerie : message")


def depuis_appel(m, conv, video, joints) -> None:
    _signaler(conv.entreprise_id, "appel_entrant", {
        "conversation_id": conv.id, "expediteur_id": getattr(m, "id", None), "type_conversation": conv.type,
        "video": bool(video), "joints": int(joints or 0)})


def depuis_reaction(m, msg, emoji) -> None:
    _signaler(msg.conversation.entreprise_id, "reaction_message", {
        "conversation_id": msg.conversation_id, "message_id": msg.id, "membre_id": getattr(m, "id", None), "emoji": str(emoji or "")[:16]})


def depuis_avis(m, msg, valeur) -> None:
    _signaler(msg.conversation.entreprise_id, "avis_message", {
        "conversation_id": msg.conversation_id, "message_id": msg.id, "membre_id": getattr(m, "id", None), "valeur": valeur})


def depuis_chatbot_indisponible(msg, cfg, erreur="") -> None:
    _signaler(msg.conversation.entreprise_id, "chatbot_indisponible", {
        "conversation_id": msg.conversation_id, "message_id": msg.id, "agent_id": cfg.agent_id, "portee": cfg.portee,
        "erreur": str(erreur or "")[:200]})


def depuis_publicite(m, publicite, valeur, avec_texte) -> None:
    _signaler(m.entreprise_id, "publicite_reaction", {
        "publicite_id": publicite.id, "membre_id": getattr(m, "id", None), "valeur": valeur, "avec_commentaire": bool(avec_texte)})
