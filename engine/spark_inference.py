"""Inférence par LOTS répartie sur les nœuds Spark, sans modifier `ia_integration` ni ses appelants.

Une ligne se prédit en quelques millisecondes : l'aller-retour Spark coûterait plus cher, elle reste ici. Un lot (liste de lignes envoyée à
`api_ia_inferer`, ou toute table à scorer) peut au contraire valoir des minutes (forêt, KNN, SVM sur des centaines de milliers de lignes).

  1. `ia_integration.lancer_inference` est enveloppée (une fois ; `api_ia_inferer` ne change pas).
  2. Lot éligible = type de modèle à lignes indépendantes (sklearn supervisé, MLP), mode « numerique », matrice (≥ 2 lignes) de la bonne largeur.
     Les modèles à séquences (RNN, CNN, transformer…) lisent une matrice comme UNE séquence, les non supervisés (projection, groupes) ne sont pas
     toujours indépendants d'une ligne à l'autre : ils restent ici.
  3. Les lignes sont déposées une fois dans le dossier d'échange ; chaque nœud charge le .gy (dossier média commun) et appelle la MÊME
     `lancer_inference` d'origine sur sa plage. L'initiateur recolle les listes dans l'ordre : le résultat est celui d'un seul appel.
  4. Sans limite fixe : local ou Spark est MESURÉ par classe de taille (secondes par ligne), une mesure sur 25 est rafraîchie.
Spark absent, inactif, en panne, résultats non recollables : l'appel d'origine s'exécute ici, comme avant.

Le FINE-TUNING n'a rien à ajouter : `tasks.py` appelle `lancer_entrainement(modele, finetune=...)`, déjà enveloppée par spark_modeles, donc l'affinage
part sur un nœud comme tout entraînement (même verrou, même suivi en base).
"""
import functools
import logging
import shutil
import threading
import time
import uuid

import numpy as np
from engine.i18n import t as _gt  # noqa: E402

log = logging.getLogger("engine.spark_inference")

TACHE = "ia.inferer"
EXPLORATION = 25
TYPES_LIGNES_INDEPENDANTES = ("sklearn_rf", "sklearn_gbm", "sklearn_svm", "sklearn_knn", "sklearn_lr", "sklearn_nb", "sklearn_dt",
                              "sklearn_ridge", "sklearn_lasso", "mlp")
_verrou = threading.RLock()
_stats = {}                 # classe de taille -> {"local": s/ligne, "spark": s/ligne, "v": visites}
_original = None
_fait = False


def _classe(n):
    return int(max(n, 1)).bit_length()


def _periode(b):
    """Explorer le chemin perdant coûte un aller-retour Spark : très rare quand il est de loin le plus lent (petit lot : ×1000), normal sinon."""
    return EXPLORATION if max(b["local"], b["spark"]) < 20 * min(b["local"], b["spark"]) else EXPLORATION * 40


def _choix(n):
    with _verrou:
        b = _stats.setdefault(_classe(n), {"local": None, "spark": None, "v": 0})
        b["v"] += 1
        if b["local"] is None:
            return False
        if b["spark"] is None:
            return True
        mieux = b["spark"] < b["local"]
        return (not mieux) if b["v"] % _periode(b) == 0 else mieux


def _noter(chemin, n, secondes):
    with _verrou:
        b = _stats.setdefault(_classe(n), {"local": None, "spark": None, "v": 0})
        s = secondes / max(n, 1)
        b[chemin] = s if b[chemin] is None else 0.7 * b[chemin] + 0.3 * s


def _delai(n):
    with _verrou:
        local = _stats.get(_classe(n), {}).get("local")
    return max(60.0, 3.0 * local * n + 30.0) if local else 120.0


# ── Côté nœud ───────────────────────────────────────────────────────────────────────

def tranche(modele_id, lignes, debut, fin):
    """Tâche Spark : prédit les lignes debut..fin du fichier d'échange avec l'inférence d'origine."""
    from . import ia_integration as ia
    from . import reseau_distribue as rd
    from .models import ModeleIA
    x = np.load(rd._sur(lignes), allow_pickle=False)["x"][debut:fin]
    return (_original or ia.lancer_inference)(ModeleIA.objects.get(pk=modele_id), x)


# ── Côté initiateur ─────────────────────────────────────────────────────────────────

def _lot(modele_ia, entree, kw):
    """La matrice de lignes si ce lot peut être réparti, sinon None."""
    if modele_ia.type_modele not in TYPES_LIGNES_INDEPENDANTES or not modele_ia.fichier_modele:
        return None
    if kw.get("modele_charge") is not None or kw.get("rate") or isinstance(entree, (str, bytes, dict)):
        return None
    structure = modele_ia.structure_entree or {}
    if structure.get("mode", "numerique") != "numerique":
        return None
    try:
        x = np.asarray(entree, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    largeur = structure.get("n_features")
    if x.ndim != 2 or len(x) < 2 or (largeur is not None and x.shape[1] != int(largeur)):
        return None
    return x


def _tranches(n):
    try:
        from . import spark_distribution as sd
        cfg = sd.config()
        if not cfg["actif"] or sd.pause_en_cours():
            return 0
        k = min(cfg["ressources"]["partitions_calcul"], n)
        return k if k >= 2 else 0
    except Exception:
        return 0


def _recoller(parties, tailles):
    """Les résultats partiels mis bout à bout ; None si une clé n'est pas une liste d'une valeur par ligne (le lot est alors refait ici)."""
    if any(list(p) != list(parties[0]) for p in parties):
        return None
    sortie = {}
    for cle in parties[0]:
        valeurs = [p[cle] for p in parties]
        if not all(isinstance(v, list) and len(v) == t for v, t in zip(valeurs, tailles)):
            return None
        sortie[cle] = [e for v in valeurs for e in v]
    return sortie


def _repartir(modele_ia, x, k):
    from . import reseau_distribue as rd
    from . import spark_taches as st
    dossier = rd._racine() / uuid.uuid4().hex
    dossier.mkdir()
    try:
        np.savez(dossier / "x.npz", x=x)
        plages = rd._plages(len(x), k)
        sorties = st.executer(TACHE, [{"args": [modele_ia.pk, str(dossier / "x.npz"), a, b]} for a, b in plages],
                              delai_s=_delai(len(x)), forcer=True)
        if not all(s["ok"] for s in sorties):
            return None
        return _recoller([s["valeur"] for s in sorties], [b - a for a, b in plages]), all(s.get("ou") == "spark" for s in sorties)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def _envelopper(original):
    @functools.wraps(original)
    def lancer_inference(modele_ia, entree, **kw):
        x = _lot(modele_ia, entree, kw)
        k = _tranches(len(x)) if x is not None else 0
        if k and _choix(len(x)):
            t0 = time.perf_counter()
            try:
                res = _repartir(modele_ia, x, k)
            except Exception:
                log.exception(_gt("rg5.msg.002"))
                res = None
            if res and res[0] is not None:
                if res[1]:       # une plage refaite ici (nœud occupé, repli) fausserait la mesure Spark
                    _noter("spark", len(x), time.perf_counter() - t0)
                return res[0]
        t0 = time.perf_counter()
        sortie = original(modele_ia, entree, **kw)
        if x is not None:
            _noter("local", len(x), time.perf_counter() - t0)
        return sortie
    lancer_inference._spark_inference = True
    return lancer_inference


def activer():
    """Idempotent. AVEC Spark et ia_integration : enveloppe lancer_inference. SANS : sans effet. Rend True la 1re fois."""
    global _original, _fait
    with _verrou:
        if _fait:
            return False
        try:
            from . import ia_integration as ia
        except Exception:
            return False
        courante = getattr(ia, "lancer_inference", None)
        if courante is None or getattr(courante, "_spark_inference", False):
            return False
        _original = courante
        ia.lancer_inference = _envelopper(courante)
        _fait = True
        return True
