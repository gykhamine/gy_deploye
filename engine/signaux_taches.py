"""SIGNAUX -> TÂCHES (noyau commun) : un événement d'une page (messagerie, finances…) lance la tâche choisie pour son type, sans perte.

Même réglage que les autres pages (alertes_actions.py : source + type d'alerte -> tâche de la page Tâches, modèle ActionAlerte ; fenêtre « Tâche
lancée par alerte » de alertes_taches.js). Les points d'appel propres à chaque page sont dans messagerie_signaux.py et finances_signaux.py.

AUCUN délai de repos : chaque signal lance la tâche. Une tâche déjà en cours n'accepte pas de second lancement simultané ; les signaux qui arrivent
pendant ce temps sont gardés (cache partagé ; à défaut, mémoire du processus, 200 au plus) puis partent TOUS ensemble dans un seul lancement, dès la
fin de l'exécution en cours (tasks._lancer_tache_planifiee appelle sortir_tache). Le script reçoit alors contexte["alertes"] (une entrée par signal,
dans l'ordre d'arrivée), contexte["nombre"], et, pour le premier signal, les champs à plat (source, type_alerte…). Des identifiants, jamais le
contenu : le script lit lui-même ce dont il a besoin par l'agent GY.

Garde-fou : un signal émis PENDANT l'exécution d'une tâche (par exemple une tâche qui envoie un message ou enregistre une écriture) est ignoré,
sinon une tâche pourrait se relancer elle-même sans fin. Ne lève jamais : la page d'origine ne doit jamais échouer à cause d'une tâche.
"""
from __future__ import annotations

import contextvars
import json
import logging
import threading
import time
from contextlib import contextmanager

logger = logging.getLogger(__name__)

MAX_EN_ATTENTE = 200          # signaux gardés au plus par tâche pendant qu'elle tourne (les plus anciens partent en premier)
DUREE_ATTENTE_S = 86400
TAILLE_MAX_CONTEXTE = 20000   # octets JSON du contexte transmis au script

_en_tache = contextvars.ContextVar("signaux_taches_en_tache", default=False)
_verrou_local = threading.Lock()
_memoire: dict = {}           # secours quand le cache partagé est indisponible


# ── État « une tâche s'exécute dans ce fil » ───────────────────────────────────────────────────────────────

def entrer_tache():
    """Marque le fil courant comme exécutant une tâche ; renvoie le jeton à rendre à sortir_tache."""
    return _en_tache.set(True)


def sortir_tache(jeton, tache_id=None) -> None:
    """Fin d'exécution d'une tâche : lève la marque, puis lance, s'il y en a, les signaux gardés pendant l'exécution. Ne lève jamais."""
    try:
        if jeton is not None:
            _en_tache.reset(jeton)
    except Exception:
        _en_tache.set(False)
    if tache_id is None:
        return
    try:
        _lancer_en_attente(tache_id)
    except Exception:
        logger.exception("signaux messagerie : reprise après la tâche %s", tache_id)


# ── Stockage des signaux en attente (cache partagé, sinon mémoire) ─────────────────────────────────────────

def _cle(tache_id) -> str:
    return f"msgsig:attente:{int(tache_id)}"


@contextmanager
def _verrou(tache_id):
    """Exclusion mutuelle courte entre les processus (cache.add est atomique) et entre les fils (verrou local)."""
    cle = f"msgsig:verrou:{int(tache_id)}"
    pris_cache = False
    with _verrou_local:
        try:
            from django.core.cache import cache
            fin = time.monotonic() + 2.0
            while time.monotonic() < fin:
                if cache.add(cle, 1, 10):
                    pris_cache = True
                    break
                time.sleep(0.02)
        except Exception:
            pris_cache = False
        try:
            yield
        finally:
            if pris_cache:
                try:
                    from django.core.cache import cache
                    cache.delete(cle)
                except Exception:
                    pass


def _lire(tache_id) -> list:
    try:
        from django.core.cache import cache
        valeur = cache.get(_cle(tache_id))
        if isinstance(valeur, list):
            return valeur
    except Exception:
        pass
    return list(_memoire.get(int(tache_id), []))


def _ecrire(tache_id, liste: list) -> None:
    liste = liste[-MAX_EN_ATTENTE:]
    _memoire[int(tache_id)] = list(liste)
    try:
        from django.core.cache import cache
        cache.set(_cle(tache_id), liste, DUREE_ATTENTE_S)
    except Exception:
        pass


def _vider(tache_id) -> None:
    _memoire.pop(int(tache_id), None)
    try:
        from django.core.cache import cache
        cache.delete(_cle(tache_id))
    except Exception:
        pass


def _empiler(tache_id, evenement: dict) -> None:
    with _verrou(tache_id):
        _ecrire(tache_id, _lire(tache_id) + [evenement])


def _depiler(tache_id) -> list:
    with _verrou(tache_id):
        liste = _lire(tache_id)
        _vider(tache_id)
        return liste


def _remettre(tache_id, evenements: list) -> None:
    """Remet EN TÊTE (avant ceux arrivés entre-temps) les signaux d'un lancement qui n'a pas eu lieu."""
    with _verrou(tache_id):
        _ecrire(tache_id, list(evenements) + _lire(tache_id))


# ── Contexte transmis au script ───────────────────────────────────────────────────────────────────────

def _simple(contexte) -> dict:
    """Valeurs simples uniquement (JSON, donc transmissibles à Celery)."""
    sortie = {}
    for k, v in (contexte or {}).items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            sortie[str(k)] = v if not isinstance(v, str) else v[:400]
        elif isinstance(v, dict) and k == "correspondance":   # la ligne trouvée par QR code : un seul niveau, valeurs rendues simples
            sortie[k] = {str(c): (x if isinstance(x, (bool, int, float)) or x is None else str(x)[:400]) for c, x in v.items()}
    return sortie


def construire_contexte(evenements: list) -> dict:
    """Premier signal à plat + « nombre » + « alertes » (tous les signaux). Si le tout dépasse la taille permise, les plus anciens sont
    écartés de la liste (« nombre » reste exact, « tronque » le dit)."""
    total = len(evenements)
    gardes = list(evenements)
    while len(gardes) > 1 and len(json.dumps(gardes, ensure_ascii=False)) > TAILLE_MAX_CONTEXTE:
        gardes = gardes[len(gardes) // 4 + 1:]
    contexte = dict(gardes[0]) | {"nombre": total, "alertes": gardes}
    if len(gardes) < total:
        contexte["tronque"] = True
    return contexte


# ── Lancement ─────────────────────────────────────────────────────────────────────────────────────────

def _lancer_en_attente(tache_id) -> bool:
    """Lance la tâche avec tous les signaux gardés, si elle n'est pas déjà en cours. Renvoie True si un lancement a eu lieu."""
    from . import declencheurs
    from .models import TachePlanifiee
    tache = TachePlanifiee.objects.filter(id=tache_id).first()
    if tache is None or not tache.actif:
        _depiler(tache_id)          # tâche supprimée ou suspendue : rien à relancer, on ne garde pas de reste
        return False
    if tache.statut == "en_cours":
        return False                # les signaux restent gardés ; la fin de l'exécution les relancera
    evenements = _depiler(tache_id)
    if not evenements:
        return False
    contexte = declencheurs._contexte_execution(str(evenements[0].get("source") or ""), None, construire_contexte(evenements))
    if declencheurs._lancer(tache, contexte) is False:   # un lancement concurrent a gagné la course : on garde les signaux pour la suite
        _remettre(tache_id, evenements)
        return False
    return True


def signaler(entreprise_id, source: str, type_alerte: str, contexte=None, table_id=None) -> bool:
    """Signale à la tâche choisie pour (`source`, `type_alerte`) qu'un événement vient d'arriver. Renvoie True si une tâche est concernée
    (lancée maintenant, ou gardée pour partir dès la fin de son exécution en cours). Ne lève jamais."""
    try:
        if _en_tache.get() or not entreprise_id:
            return False
        from . import alertes_actions
        if not alertes_actions.type_valide(source, type_alerte):
            return False
        tache = alertes_actions.tache_pour(entreprise_id, source, type_alerte, table_id)
        if tache is None or not tache.actif or tache.entreprise_id != entreprise_id:
            return False
        evenement = _simple(contexte) | {"source": source, "type_alerte": type_alerte, "recu_a": round(time.time(), 3)}
        _empiler(tache.id, evenement)
        _lancer_en_attente(tache.id)
        return True
    except Exception:
        logger.exception("signal %s : %s", source, type_alerte)
        return False


def signaler_tache(tache, source: str, type_alerte: str, contexte=None) -> None:
    """Comme signaler(), pour une tâche désignée directement (tâche d'un individu au scan) : aucun scan n'est perdu si elle tourne déjà."""
    try:
        if _en_tache.get() or tache is None or not tache.actif:
            return
        _empiler(tache.id, _simple(contexte) | {"source": source, "type_alerte": type_alerte, "recu_a": round(time.time(), 3)})
        _lancer_en_attente(tache.id)
    except Exception:
        logger.exception("signal %s : %s", source, type_alerte)
