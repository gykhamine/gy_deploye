"""Entraînement réparti pour TOUS les moteurs de réseau (numpy ET JAX), sans réécrire aucun module existant.

Le trou comblé : `reseau_distribue.activer()` n'enveloppe que `reseau_neuronal.Reseau`. `reseau_jax.ReseauJax` redéfinit sa propre
`gradients` : l'enveloppe ne s'y appliquait jamais, donc les réseaux « fantômes » (qui utilisent JAX quand il est installé) ne
partaient pas vers Spark. Ici, chaque classe de réseau qui possède sa propre `gradients` est enveloppée, une seule fois.

Les mêmes briques que reseau_distribue sont réutilisées (dossier d'échange, tranches, tâche `reseau.gradient`) : le worker calcule avec
la méthode numpy de référence, l'initiateur additionne et applique son propre pas (Adam numpy ou Optax) : résultat identique.

SANS LIMITE FIXE. Plus de seuil de lignes : le choix local / réparti est MESURÉ, par classe de taille de lot (puissance de 2), en
secondes par ligne (moyenne mobile). Premier pas d'une classe : ici (mesure) ; second : Spark (mesure) ; ensuite le plus rapide gagne, et
un pas sur EXPLORATION prend l'autre chemin pour que la mesure ne vieillisse pas. Un lot de 50 lignes reste donc ici tant que Spark est
plus lent, et un lot d'un million de lignes part dès le deuxième pas, sans réglage.

PAR LE MIDDLEWARE. `EntrainementSparkMiddleware` (settings.MIDDLEWARE, après SparkTunnelMiddleware) active tout à la première requête ;
les processus sans requête (worker Celery, où l'entraînement tourne vraiment) passent par `AppConfig.ready`, qui appelle la même `activer_tout`.

AVEC / SANS. Sans JAX (ou flax/optax absents) : seule la classe numpy est concernée, déjà branchée. Spark inactif, en pause ou en échec :
la méthode d'origine s'exécute ici, comme avant. `activer_tout` ne lève jamais.
"""
import functools
import importlib.util
import logging
import threading
import time

import numpy as np

from engine import reseau_distribue as rd
from engine import reseau_neuronal as rn
from engine.i18n import t as _gt  # noqa: E402

log = logging.getLogger("engine.spark_entrainement")

EXPLORATION = 25            # un pas sur 25 (par classe de taille) prend le chemin qui n'est pas le meilleur, pour rafraîchir sa mesure
_verrou = threading.RLock()
_fait = False
_stats = {}                 # classe de taille -> {"local": s/ligne, "spark": s/ligne, "v": visites}


def _ema(ancien, nouveau, a=0.3):
    return nouveau if ancien is None else (1 - a) * ancien + a * nouveau


def _tranches(n):
    """Nombre de tranches (0 = rester ici). Aucun seuil de lignes : seules la disponibilité de Spark et le nombre de partitions bornent."""
    try:
        from . import spark_distribution as sd
        cfg = sd.config()
        if not cfg["actif"] or sd.pause_en_cours():
            return 0
        k = min(cfg["ressources"]["partitions_calcul"], n)
        return k if k >= 2 else 0
    except Exception:
        return 0


def _periode(b):
    """Explorer le chemin perdant coûte un aller-retour Spark : très rare quand il est de loin le plus lent (petit lot : ×1000), normal sinon."""
    return EXPLORATION if max(b["local"], b["spark"]) < 20 * min(b["local"], b["spark"]) else EXPLORATION * 40


def _choix(n):
    """True = répartir. Décision mesurée par classe de taille ; voir l'en-tête du module."""
    with _verrou:
        b = _stats.setdefault(n.bit_length(), {"local": None, "spark": None, "v": 0})
        b["v"] += 1
        if b["local"] is None:
            return False
        if b["spark"] is None:
            return True
        mieux = b["spark"] < b["local"]
        return (not mieux) if b["v"] % _periode(b) == 0 else mieux


def _noter(chemin, n, secondes):
    with _verrou:
        b = _stats.setdefault(n.bit_length(), {"local": None, "spark": None, "v": 0})
        b[chemin] = _ema(b[chemin], secondes / max(n, 1))


def _repartir(self, x, y, w, decroissance, k):
    """Gradient réparti en k tranches ; None si Spark échoue (l'appelant refait tout ici)."""
    x, y, w = (np.asarray(a, dtype=float) for a in (x, y, w))
    with rd._echange(self, x=x, y=y, w=w) as (etat, donnees):
        wg = w.sum(axis=0).tolist()
        sorties = rd._lancer("reseau.gradient", [{"args": [etat, donnees, a, b, wg]} for a, b in rd._plages(len(x), k)])
    if sorties is None:
        return None
    g = {nom: sum(np.asarray(s["g"][nom]) for s in sorties) for nom in sorties[0]["g"]}
    vide = [np.zeros((1, a.shape[1])) for a in (x, y, w)]
    for nom, a in rd._local("gradients")(self, *vide, decroissance)[1].items():     # décroissance des poids : une seule fois, ici
        g[nom] = g[nom] + a
    return sum(s["num"] for s in sorties) / max(float(np.sum(w)), 1e-9), g


def _envelopper(cls):
    """Enveloppe `cls.gradients` (celle de la classe elle-même). Rend 1 si fait, 0 si déjà fait ou rien à envelopper."""
    courante = cls.__dict__.get("gradients")
    if courante is None or getattr(courante, "_spark_entrainement", False):
        return 0
    orig = cls.__dict__.get("_gradients_local") or courante      # la classe de base garde son original sous ce nom (reseau_distribue.activer)

    @functools.wraps(orig)
    def gradients(self, x, y, w, decroissance=0.0):
        n = len(x)
        k = _tranches(n)
        if k and _choix(n):
            t0 = time.perf_counter()
            res = _repartir(self, x, y, w, decroissance, k)
            if res is not None:
                _noter("spark", n, time.perf_counter() - t0)
                return res
        t0 = time.perf_counter()
        res = orig(self, x, y, w, decroissance)
        _noter("local", n, time.perf_counter() - t0)
        return res

    gradients._spark_entrainement = True
    cls.gradients = gradients
    return 1


def _classes(base):
    vues, pile = [], [base]
    while pile:
        c = pile.pop()
        if c not in vues:
            vues.append(c)
            pile.extend(c.__subclasses__())
    return vues


def activer_tout():
    """Idempotent, thread-safe, ne lève jamais. Rend le nombre de classes enveloppées la première fois, 0 ensuite."""
    global _fait
    if _fait:
        return 0
    with _verrou:
        if _fait:
            return 0
        n = 0
        try:
            try:
                rd.activer()                                   # inférence répartie + gradient de la classe numpy (comme avant)
            except Exception:
                log.exception(_gt("rg5.msg.030"))
            try:
                if importlib.util.find_spec("jax") is not None:
                    from . import reseau_jax  # noqa: F401     # AVEC JAX : la classe existe, on peut l'envelopper
            except Exception:
                log.info(_gt("rg5.msg.031"))     # SANS JAX : rien d'autre à faire
            for cls in _classes(rn.Reseau):
                n += _envelopper(cls)
            try:
                from . import spark_modeles          # entraînements de modèles IA complets (tous types) lancés sur un nœud
                spark_modeles.activer()
            except Exception:
                log.exception(_gt("rg5.msg.032"))
        except Exception:
            log.exception(_gt("rg5.msg.029"))
        _fait = True
        return n


class EntrainementSparkMiddleware:
    """Active l'entraînement réparti à la première requête (tous moteurs). Ne fait jamais échouer une requête."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            activer_tout()
        except Exception:
            pass
        return self.get_response(request)
