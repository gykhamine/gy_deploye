"""Entraînement ET inférence du réseau neuronal répartis sur les nœuds, SANS réécrire reseau_neuronal.py.

Tous les nœuds voient le même système de fichiers : rien ne voyage dans les lots, sauf des chemins et des plages de lignes.
À chaque pas, l'initiateur dépose un FICHIER D'ÉTAT (poids, float64) et les données du lot dans un dossier d'échange ; chaque nœud lit
sa tranche de lignes, calcule son gradient avec la MÊME méthode `Reseau.gradients`, et l'initiateur additionne les gradients puis
applique le MÊME `Reseau.pas` (Adam, écrêtage) : le résultat est celui du calcul sur un seul nœud (exactitude testée).

  * Normalisation : `gradients` divise par la somme des poids du lot ; une ligne factice (poids = reste, écart nul) ramène chaque tranche
    au dénominateur du lot entier, donc la somme des gradients des tranches est le gradient du lot.
  * Décroissance des poids : ajoutée UNE fois, par l'initiateur (gradient d'un lot à poids nuls), jamais par tranche.
  * Inférence : `predire` découpe les lignes, chaque nœud prédit sa plage, les résultats sont recollés dans l'ordre.
  * Petit lot, Spark inactif/en pause/en échec : la méthode d'origine s'exécute ici, comme avant.
`activer()` enveloppe deux méthodes de la classe (une fois) ; rien d'autre n'est modifié.
"""
import contextlib
import os
import shutil
import uuid
from pathlib import Path

import numpy as np

from engine import reseau_neuronal as rn
from engine.i18n import t as _gt  # noqa: E402

TRANCHE_MIN = 5000          # valeur par défaut ; réglable : spark_config `taches.tranche_min`. lignes minimum par tâche : en dessous de 2 tranches, le lot reste ici (un aller-retour Spark coûte plus cher)


def _racine():
    d = os.environ.get("GYPLATFORM_SPARK_ECHANGE")
    if not d:
        from django.conf import settings
        from .stockage import SYSTEME
        d = Path(settings.MEDIA_ROOT) / SYSTEME / "spark_entrainement"
    Path(d).mkdir(parents=True, exist_ok=True)
    return Path(d).resolve()


def _sur(chemin):
    """Un worker ne lit que dans le dossier d'échange : un chemin venu d'ailleurs est refusé."""
    c = Path(chemin).resolve()
    if _racine() not in c.parents:
        raise ValueError(_gt("rg5.msg.027"))
    return c


def _local(nom):
    return getattr(rn.Reseau, f"_{nom}_local", None) or getattr(rn.Reseau, nom)     # la méthode d'origine, jamais la version enveloppée


# ── Côté worker : une tranche de lignes ──────────────────────────────────────────────

def _charger(etat):
    z = np.load(_sur(etat), allow_pickle=False)
    return rn.Reseau({k: z[k] for k in z.files})


def gradient_tranche(etat, donnees, debut, fin, w_global):
    r, d = _charger(etat), np.load(_sur(donnees), allow_pickle=False)
    x, y, w = d["x"][debut:fin], d["y"][debut:fin], d["w"][debut:fin]
    zero = np.zeros((1, x.shape[1]))
    reste = np.maximum(np.asarray(w_global, dtype=float) - w.sum(axis=0), 0.0)
    xa, ya, wa = np.vstack([x, zero]), np.vstack([y, _local("predire")(r, zero)]), np.vstack([w, reste])   # ligne factice : écart nul, poids = reste
    g = _local("gradients")(r, xa, ya, wa, 0.0)[1]
    return {"g": g, "num": float(np.sum(w * (_local("predire")(r, x) - y) ** 2))}


def predire_tranche(etat, donnees, debut, fin):
    return _local("predire")(_charger(etat), np.load(_sur(donnees), allow_pickle=False)["x"][debut:fin])


# ── Côté initiateur ──────────────────────────────────────────────────────────────────

def _parts(n):
    """Nombre de tranches (0 = rester ici)."""
    try:
        from . import spark_distribution as sd
        cfg = sd.config()
        if not cfg["actif"] or sd.pause_en_cours():
            return 0
        k = min(cfg["ressources"]["partitions_calcul"], n // max(1, cfg["taches"].get("tranche_min", TRANCHE_MIN)))
        return k if k >= 2 else 0
    except Exception:
        return 0


def _plages(n, k):
    t = -(-n // k)
    return [(a, min(a + t, n)) for a in range(0, n, t)]


@contextlib.contextmanager
def _echange(reseau, **donnees):
    dossier = _racine() / uuid.uuid4().hex
    dossier.mkdir()
    try:
        np.savez(dossier / "etat.npz", **{k: np.asarray(a, dtype=float) for k, a in reseau.p.items()})
        np.savez(dossier / "donnees.npz", **{k: np.asarray(a, dtype=float) for k, a in donnees.items()})
        yield str(dossier / "etat.npz"), str(dossier / "donnees.npz")
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def _lancer(nom, lots):
    from . import spark_taches
    sorties = spark_taches.executer(nom, lots, forcer=True)
    return [s["valeur"] for s in sorties] if all(s["ok"] for s in sorties) else None     # un échec : la méthode d'origine refait tout ici


def gradients(self, x, y, w, decroissance=0.0):
    k = _parts(len(x))
    if k:
        with _echange(self, x=x, y=y, w=w) as (etat, donnees):
            wg = np.asarray(w).sum(axis=0).tolist()
            sorties = _lancer("reseau.gradient", [{"args": [etat, donnees, a, b, wg]} for a, b in _plages(len(x), k)])
        if sorties is not None:
            g = {nom: sum(np.asarray(s["g"][nom]) for s in sorties) for nom in sorties[0]["g"]}
            vide = [np.zeros((1, a.shape[1])) for a in (x, y, w)]
            for nom, a in _local("gradients")(self, *vide, decroissance)[1].items():       # décroissance des poids : une seule fois, ici
                g[nom] = g[nom] + a
            return sum(s["num"] for s in sorties) / max(float(np.sum(w)), 1e-9), g
    return _local("gradients")(self, x, y, w, decroissance)


def predire(self, x):
    x = np.atleast_2d(np.asarray(x, dtype=float))
    k = _parts(len(x))
    if k:
        with _echange(self, x=x) as (etat, donnees):
            sorties = _lancer("reseau.predire", [{"args": [etat, donnees, a, b]} for a, b in _plages(len(x), k)])
        if sorties is not None:
            return np.vstack([np.asarray(s) for s in sorties])
    return _local("predire")(self, x)


def activer():
    """Enveloppe `Reseau.gradients` et `Reseau.predire` (une seule fois par processus) : tout l'entraînement existant en profite, inchangé."""
    if hasattr(rn.Reseau, "_gradients_local"):
        return False
    rn.Reseau._gradients_local, rn.Reseau._predire_local = rn.Reseau.gradients, rn.Reseau.predire
    rn.Reseau.gradients, rn.Reseau.predire = gradients, predire
    return True
