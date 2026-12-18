"""UN seul entraînement de forêt aléatoire réparti sur les nœuds (les arbres sont indépendants), sans réécrire IA/train/sklearn_models.py.

Principe. `train_sklearn_rf` (découpage train/test, métriques, sauvegarde .gy, retour) reste EXACTEMENT tel qu'il est. On ne remplace que le nom
`RandomForestClassifier` dans le module `IA.train.sklearn_models` par une sous-classe dont seule `fit` change :

  1. Les données d'apprentissage sont déposées UNE fois dans le dossier d'échange (aucune donnée ne voyage dans les lots).
  2. Chaque nœud entraîne `n_i` arbres (graines distinctes, dérivées de `random_state` : reproductible) et dépose sa forêt dans le dossier.
  3. L'initiateur concatène les `estimators_` : c'est la fusion classique d'une forêt (mêmes classes, mêmes paramètres), puis la forêt
     redevient un VRAI `RandomForestClassifier` : le pickle du .gy ne référence jamais cette sous-classe (sûr pour l'inférence et pour
     le dépickleur restreint, même sans ce module).

Équivalence. Forêt de même taille et de même loi, mais pas identique bit à bit à un `fit` local avec la même graine (les arbres tirent d'autres
graines). Qualité statistiquement équivalente, et reproductible : mêmes données + même `random_state` + même nombre de tranches = même forêt.

SANS LIMITE FIXE : comme pour les gradients, le choix local / réparti est mesuré par classe de taille (lignes × colonnes × arbres) ; le délai
Spark est calculé depuis la mesure locale. Spark absent, inactif, en panne, ou cas non fusionnable (oob_score, warm_start, class_weight en dict,
données non numpy, classes qui divergent) : `fit` d'origine, ici.
"""
import importlib
import json
import logging
import os
import pickle
import shutil
import sys
import threading
import time
import uuid

import numpy as np
from engine.i18n import t as _gt  # noqa: E402

log = logging.getLogger("engine.spark_forets")

TACHE = "ia.foret"
EXPLORATION = 10
_verrou = threading.RLock()
_stats = {}                 # classe de taille -> {"local": s/unité, "spark": s/unité, "v": visites}
_fait = False


def _ema(ancien, nouveau, a=0.3):
    return nouveau if ancien is None else (1 - a) * ancien + a * nouveau


def _classe(travail):
    return int(max(travail, 1)).bit_length()


def _choix(travail):
    with _verrou:
        b = _stats.setdefault(_classe(travail), {"local": None, "spark": None, "v": 0})
        b["v"] += 1
        if b["local"] is None:
            return False
        if b["spark"] is None:
            return True
        mieux = b["spark"] < b["local"]
        return (not mieux) if b["v"] % EXPLORATION == 0 else mieux


def _noter(chemin, travail, secondes):
    with _verrou:
        b = _stats.setdefault(_classe(travail), {"local": None, "spark": None, "v": 0})
        b[chemin] = _ema(b[chemin], secondes / max(travail, 1))


def _delai(travail):
    """Délai Spark : large devant l'estimation locale (mesurée), jamais sous le délai habituel."""
    with _verrou:
        local = _stats.get(_classe(travail), {}).get("local")
    return max(60.0, 3.0 * local * travail + 30.0) if local else 120.0


# ── Côté nœud ───────────────────────────────────────────────────────────────────────

def arbres(donnees, params, n_arbres, graine, sortie):
    """Tâche Spark : entraîne `n_arbres` arbres sur les données du dossier d'échange et dépose la forêt (pickle) dans `sortie`."""
    from sklearn.ensemble import RandomForestClassifier
    from engine import reseau_distribue as rd
    d = np.load(rd._sur(donnees), allow_pickle=False)
    foret = RandomForestClassifier(n_estimators=int(n_arbres), random_state=int(graine), n_jobs=-1, **params)
    foret.fit(d["X"], d["y"], sample_weight=d["w"] if "w" in d.files else None)
    with open(rd._sur(sortie), "wb") as f:
        pickle.dump(foret, f, protocol=4)
    return {"n": int(n_arbres)}


# ── Côté initiateur ─────────────────────────────────────────────────────────────────

_IGNORES = {"n_estimators", "random_state", "n_jobs", "warm_start", "oob_score", "verbose"}


def _parametres(foret):
    """Paramètres transportables (JSON) ; None = cas non fusionnable, `fit` local."""
    if foret.oob_score or foret.warm_start or isinstance(foret.class_weight, dict):
        return None
    p = {k: v for k, v in foret.get_params(deep=False).items() if k not in _IGNORES}
    try:
        json.dumps(p)
    except (TypeError, ValueError):
        return None
    return p


def _eligible(foret, X, y, w):
    return (isinstance(X, np.ndarray) and isinstance(y, np.ndarray) and X.dtype.kind in "biuf" and y.dtype.kind in "biufUS"
            and (w is None or isinstance(w, np.ndarray)) and int(foret.n_estimators) >= 2 and _parametres(foret) is not None)


def _tailles(total, k):
    base, reste = divmod(total, k)
    return [base + 1] * reste + [base] * (k - reste)


def _fusionner(foret, parties):
    """Concatène les arbres des `parties` dans `foret` (mêmes classes exigées) ; False si elles divergent."""
    premiere = parties[0]
    if any(not np.array_equal(p.classes_, premiere.classes_) or p.n_features_in_ != premiere.n_features_in_ for p in parties[1:]):
        return False
    arbres_tous = [a for p in parties for a in p.estimators_]
    init = set(foret.get_params(deep=False))
    for cle, val in premiere.__dict__.items():
        if cle not in init:                       # tout l'état appris ; les paramètres (graine, n_jobs…) restent ceux de `foret`
            setattr(foret, cle, val)
    foret.estimators_ = arbres_tous
    return True


def _repartir(foret, X, y, w, k, travail):
    from . import reseau_distribue as rd
    from . import spark_taches as st
    params = _parametres(foret)
    tailles = _tailles(int(foret.n_estimators), k)
    graines = np.random.SeedSequence(foret.random_state).generate_state(len(tailles))
    dossier = rd._racine() / uuid.uuid4().hex
    dossier.mkdir()
    try:
        extra = {} if w is None else {"w": w}
        np.savez(dossier / "d.npz", X=X, y=y, **extra)
        chemins = [dossier / f"f{i}.pkl" for i in range(len(tailles))]
        lots = [{"args": [str(dossier / "d.npz"), params, n, int(g), str(c)]} for n, g, c in zip(tailles, graines, chemins)]
        t0 = time.perf_counter()
        sorties = st.executer(TACHE, lots, delai_s=_delai(travail), forcer=True)
        if not all(s["ok"] for s in sorties):
            return False
        parties = []
        for c in chemins:
            with open(rd._sur(c), "rb") as f:
                parties.append(pickle.load(f))
        if not _fusionner(foret, parties):
            return False
        if all(s.get("ou") == "spark" for s in sorties):     # une partie refaite ici (nœud occupé, repli) fausserait la mesure Spark
            _noter("spark", travail, time.perf_counter() - t0)
        return True
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def _classe_repartie(base):
    class ForetRepartie(base):
        def fit(self, X, y, sample_weight=None):
            try:
                if _eligible(self, X, y, sample_weight):
                    from . import spark_entrainement as se
                    travail = X.shape[0] * X.shape[1] * int(self.n_estimators)
                    k = se._tranches(int(self.n_estimators))
                    if k and _choix(travail):
                        try:
                            if _repartir(self, X, y, sample_weight, k, travail):
                                return self
                        except Exception:
                            log.exception(_gt("rg5.msg.025"))
                    t0 = time.perf_counter()
                    super().fit(X, y, sample_weight=sample_weight)
                    _noter("local", travail, time.perf_counter() - t0)
                    return self
                return super().fit(X, y, sample_weight=sample_weight)
            finally:
                self.__class__ = base            # un VRAI RandomForestClassifier : le pickle ne référence jamais cette sous-classe
    return ForetRepartie


def activer(charger=True):
    """Idempotent. AVEC sklearn et IA : remplace le nom dans IA.train.sklearn_models et enregistre la tâche. SANS : sans effet. Rend True la 1re fois.
    charger=False (démarrage du serveur) : n'importe PAS IA ici ; si IA n'est pas encore chargé, rien n'est fait (branché au premier entraînement)."""
    global _fait
    with _verrou:
        if _fait:
            return False
        if not charger and "IA.train.sklearn_models" not in sys.modules:
            return False
        try:
            skm = importlib.import_module("IA.train.sklearn_models")
            base = skm.RandomForestClassifier
            from . import spark_taches as st
        except Exception:
            return False                      # pas de sklearn / pas de moteur IA dans ce processus : rien à brancher
        st.FONCTIONS.setdefault(TACHE, "engine.spark_forets:arbres")
        skm.RandomForestClassifier = _classe_repartie(base)
        _fait = True
        return True
