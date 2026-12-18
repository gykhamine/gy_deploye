"""Quartiles, médianes et percentiles EXACTS répartis sur plusieurs nœuds (non décomposables par simple fusion, contrairement aux moments).

Méthode en passes, sans jamais faire voyager la colonne : chaque nœud lit SA plage de lignes dans le fichier commun (comme `reseau_distribue`),
ne renvoie que de petits résumés, l'initiateur les fusionne.

  1. bilan      : n, min, max de chaque plage (valeurs finies seulement, comme `statistiques._reel`) ;
  2. histogramme: `k` classes entre deux bornes ; on garde, par classe, l'effectif ET son min/max réels. La classe qui contient le rang voulu
                  est retenue : si son min == son max, la valeur est connue ; si elle tient sous `plafond` valeurs, une dernière passe les
                  rapatrie (triées) ; sinon on recommence dans cette seule classe (le nombre de valeurs diminue à chaque tour) ;
  3. interpolation linéaire entre les deux valeurs voisines du rang, avec la formule de numpy : le résultat est celui de `np.quantile` sur la
                  colonne entière (testé à l'égalité, ex æquo compris).

Une plage = UNE tâche, quel que soit le nombre de rangs demandés : les intervalles de tous les rangs voyagent ensemble (`histogrammes`, `valeurs_dans`),
et seules les classes NON VIDES reviennent (réponse creuse).

Deux sortes de sources, à choisir par le dictionnaire passé aux nœuds :
  - {"tables": [...], "slug": ...} ou {"liste": [...]} : la colonne brute, lue et convertie par chaque nœud (cas de `quantiles`) ;
  - {"trie": chemin, "n": effectif} : des valeurs FINIES déjà triées, déposées dans le dossier d'échange par `spark_descriptives` (une source par tranche,
    plage = tout le fichier). Rien n'est relu ni reconverti : les bornes d'un intervalle se trouvent par recherche dichotomique dans le fichier ouvert en
    lecture mémoire-disque (`valeurs_aux_rangs`).

Aucun import de Django au chargement : un worker l'importe pour exécuter les fonctions de plage ; les tests purs tournent sans base.
"""
import math
from engine.i18n import t as _i18n_t, tf as _i18n_tf, td as _i18n_td  # noqa: F401

import numpy as np

K_CLASSES = 512             # classes par histogramme
PLAFOND_VALEURS = 200_000   # au plus ce nombre de valeurs rapatriées pour finir un rang
TOURS_MAX = 40              # garde-fou : au-delà, on rapatrie la classe telle quelle
K_TRIEES = 65_536           # sources triées : classes fines, donc peu de valeurs à rapatrier par rang (la réponse est creuse)
PLAFOND_TRIEES = 10_000
_cache = {}                 # (tables, slug) -> valeurs de la colonne lue par CE processus (même colonne pour tous les tours)


# ── Côté worker : une plage de lignes ────────────────────────────────────────────────────────────────

def _colonne(source):
    if "liste" in source:       # essais et petits lots : les valeurs sont dans la source
        return source["liste"]
    cle = (tuple(source["tables"]), source["slug"])
    if cle not in _cache:
        from .models import TableDynamique
        from .statistiques_donnees import _valeurs_colonne
        valeurs = []
        for tid in source["tables"]:
            valeurs += _valeurs_colonne(TableDynamique.objects.get(pk=tid), source["slug"])
        if len(_cache) >= 4:
            _cache.pop(next(iter(_cache)))
        _cache[cle] = valeurs
    return _cache[cle]


def _reels(valeurs):
    """Mêmes règles que `statistiques._reel` : texte numérique accepté, vide/NaN/infini écartés."""
    sortie = []
    for v in valeurs:
        if v is None:
            continue
        if isinstance(v, str):
            try:
                v = float(v.replace(",", ".").strip())
            except ValueError:
                continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            sortie.append(v)
    return np.array(sortie, dtype=float)


def ouvrir_triee(source):
    """Valeurs finies triées d'une source {"trie": chemin, "n": effectif}, ouvertes en lecture seule sans tout charger. Le fichier doit être dans le dossier
    d'échange : un chemin venu d'ailleurs est refusé."""
    from pathlib import Path
    from .reseau_distribue import _racine
    chemin = Path(source["trie"]).resolve()
    if chemin.parent != _racine():
        raise ValueError(_i18n_t("rg2.spark_descriptives.1"))
    return np.load(chemin, mmap_mode="r")[:int(source["n"])]


def _plage(source, debut, fin):
    if "trie" in source:
        return ouvrir_triee(source)[debut:fin]
    return _reels(_colonne(source)[debut:fin])


def _dans(x, lo, hi, trie):
    """Valeurs de `x` comprises entre `lo` et `hi` (bornes incluses). Un tableau trié se découpe par recherche dichotomique, sans le parcourir."""
    if trie:
        return x[np.searchsorted(x, lo, "left"):np.searchsorted(x, hi, "right")]
    return x[(x >= lo) & (x <= hi)]


def bilan(source, debut, fin):
    x = _plage(source, debut, fin)
    return {"n": int(x.size), "min": float(x.min()) if x.size else None, "max": float(x.max()) if x.size else None}


def _classes(x, lo, hi, k):
    return np.minimum(((x - lo) / (hi - lo) * k).astype(np.int64), k - 1)      # croissant avec x : des classes ordonnées, des ex æquo ensemble


def histogrammes(source, debut, fin, intervalles, k=K_CLASSES):
    """Pour CHAQUE intervalle (lo, hi) : les classes non vides de la plage, en réponse creuse {"j": numéros, "c": effectifs, "mn": plus petite valeur, "mx": plus grande}."""
    x = _plage(source, debut, fin)
    trie = "trie" in source
    sortie = []
    for lo, hi in intervalles:
        v = _dans(x, lo, hi, trie)
        if not v.size:
            sortie.append({"j": [], "c": [], "mn": [], "mx": []})
            continue
        idx = _classes(v, lo, hi, k) if hi > lo else np.zeros(v.size, dtype=np.int64)
        if not trie:                  # non triée : on groupe par classe pour trouver min et max de chacune
            ordre = np.argsort(idx, kind="stable")
            v, idx = v[ordre], idx[ordre]
        j, premier, c = np.unique(idx, return_index=True, return_counts=True)
        if trie:
            mn, mx = v[premier], v[premier + c - 1]
        else:
            mn, mx = np.minimum.reduceat(v, premier), np.maximum.reduceat(v, premier)
        sortie.append({"j": j.tolist(), "c": c.tolist(), "mn": mn.tolist(), "mx": mx.tolist()})
    return sortie


def valeurs_dans(source, debut, fin, intervalles):
    """Pour chaque intervalle (lo, hi) : les valeurs de la plage qui y tombent, triées (dernière passe d'un rang)."""
    x = _plage(source, debut, fin)
    trie = "trie" in source
    return [(_dans(x, lo, hi, True) if trie else np.sort(_dans(x, lo, hi, False))).tolist() for lo, hi in intervalles]


FONCTIONS_PLAGE = {"statistiques.bilan": bilan, "statistiques.histogrammes": histogrammes, "statistiques.valeurs_dans": valeurs_dans}


def _local(nom, lots):
    """Exécuteur sans Spark (essais, repli) : mêmes fonctions, ici."""
    return [{"ok": True, "valeur": FONCTIONS_PLAGE[nom](*lot["args"]), "erreur": "", "trace": ""} for lot in lots]


def _executeur_spark(nom, lots):
    from . import spark_taches
    return spark_taches.executer(nom, lots, forcer=True)


# ── Côté initiateur ──────────────────────────────────────────────────────────────────────────────────

def _lancer(executeur, nom, lots):
    sorties = executeur(nom, lots)
    for s in sorties:
        if not s["ok"]:
            raise RuntimeError(s["erreur"])
    return [s["valeur"] for s in sorties]


def _interpoler(a, b, t):
    """Même formule que numpy (`np.quantile`, méthode linéaire) : exacte au bit près."""
    d = b - a
    return float(b - d * (1 - t)) if t >= 0.5 else float(a + d * t)


def _rangs_voulus(n, probas):
    sortie = []
    for p in probas:
        h = (n - 1) * p
        i0 = int(math.floor(h))
        sortie.append((i0, min(i0 + 1, n - 1), h - i0))
    return sortie


def _fusion_histos(parts, k):
    """Effectifs, plus petite et plus grande valeur de chacune des k classes, sur toutes les plages."""
    c, mn, mx = np.zeros(k, dtype=np.int64), np.full(k, np.inf), np.full(k, -np.inf)
    for p in parts:
        if p["j"]:
            j = np.asarray(p["j"], dtype=np.int64)
            c[j] += np.asarray(p["c"], dtype=np.int64)
            mn[j] = np.minimum(mn[j], p["mn"])
            mx[j] = np.maximum(mx[j], p["mx"])
    return c, mn, mx


def _valeurs_aux_rangs(plages, rangs, mn, mx, executeur, k, plafond):
    """{rang (0 = plus petite valeur): valeur} pour chaque rang demandé. `plages` : [(source, début, fin)], une tâche par plage et par tour."""
    etat = {r: {"lo": mn, "hi": mx, "base": 0} for r in rangs}     # base : nombre de valeurs strictement avant `lo`
    trouvees = {}
    for _tour in range(TOURS_MAX + 1):
        ouverts = {}
        for r, e in etat.items():
            ouverts.setdefault((e["lo"], e["hi"], e["base"]), []).append(r)
        if not ouverts:
            break
        cles = list(ouverts)
        derniere = _tour == TOURS_MAX
        intervalles = [[lo, hi] for lo, hi, _base in cles]
        histos = _lancer(executeur, "statistiques.histogrammes", [{"args": [s, a, b, intervalles, k]} for s, a, b in plages])      # une tâche par plage
        a_rapatrier = []         # (rang, bornes de la classe, effectif avant la classe)
        for i, cle in enumerate(cles):
            c, mns, mxs = _fusion_histos([h[i] for h in histos], k)
            cum = np.cumsum(c)
            for r in ouverts[cle]:
                rel = r - cle[2]
                j = int(np.searchsorted(cum, rel, side="right"))      # première classe dont le cumul dépasse le rang
                avant = int(cum[j - 1]) if j else 0
                bas, haut = float(mns[j]), float(mxs[j])
                if bas == haut:
                    trouvees[r] = bas
                    del etat[r]
                elif c[j] <= plafond or derniere:
                    a_rapatrier.append((r, bas, haut, cle[2] + avant))
                else:
                    etat[r] = {"lo": bas, "hi": haut, "base": cle[2] + avant}
        if a_rapatrier:
            groupes = {}
            for r, bas, haut, debut_classe in a_rapatrier:
                groupes.setdefault((bas, haut, debut_classe), []).append(r)
            cles_v = list(groupes)
            sorties = _lancer(executeur, "statistiques.valeurs_dans", [{"args": [s, a, b, [[bas, haut] for bas, haut, _d in cles_v]]} for s, a, b in plages])
            for i, (bas, haut, debut_classe) in enumerate(cles_v):
                valeurs = np.sort(np.concatenate([np.asarray(part[i], dtype=float) for part in sorties]))
                for r in groupes[(bas, haut, debut_classe)]:
                    trouvees[r] = float(valeurs[r - debut_classe])
                    del etat[r]
    return trouvees


def quantiles(source, total, probas, taille=None, executeur=None, k=K_CLASSES, plafond=PLAFOND_VALEURS):
    """Quantiles EXACTS (interpolation linéaire, comme `np.quantile`) de la colonne `source` ({tables, slug} ou {liste}) de `total` lignes.
    `probas` : fractions entre 0 et 1. Rend {"n", "min", "max", "quantiles": {p: valeur}, "mediane"} ; valeurs None si la colonne n'a aucune valeur finie.
    `taille` : lignes par tâche (par défaut `taches.tranche_min` de la configuration Spark, sinon tout en une plage)."""
    executeur = executeur or _executeur_spark
    if taille is None:
        try:
            from . import spark_distribution as sd
            taille = sd.config()["taches"]["tranche_min"]
        except Exception:
            taille = total or 1
    taille = max(1, int(taille))
    plages = [(source, a, min(a + taille, total)) for a in range(0, total, taille)] or [(source, 0, 0)]
    bilans = _lancer(executeur, "statistiques.bilan", [{"args": list(p)} for p in plages])
    n = sum(b["n"] for b in bilans)
    if n == 0:
        return {"n": 0, "min": None, "max": None, "quantiles": {p: None for p in probas}, "mediane": None}
    mn, mx = min(b["min"] for b in bilans if b["n"]), max(b["max"] for b in bilans if b["n"])
    voulus = _rangs_voulus(n, probas)
    rangs = {r for i0, i1, _g in voulus for r in (i0, i1)} | {(n - 1) // 2, n // 2}
    v = _valeurs_aux_rangs(plages, rangs, mn, mx, executeur, max(2, int(k)), int(plafond))
    return {"n": n, "min": mn, "max": mx,
            "quantiles": {p: _interpoler(v[i0], v[i1], g) for p, (i0, i1, g) in zip(probas, voulus)},
            "mediane": float((v[(n - 1) // 2] + v[n // 2]) / 2.0)}      # comme np.median : moyenne des deux valeurs centrales


def valeurs_aux_rangs(sources, rangs, mn, mx, executeur=None, k=K_TRIEES, plafond=PLAFOND_TRIEES):
    """Valeurs EXACTES aux rangs demandés (0 = plus petite) d'une colonne répartie en tranches DÉJÀ TRIÉES : `sources` = [{"trie": chemin, "n": effectif}, …],
    `mn`, `mx` : extrêmes de la colonne. Une tâche par tranche et par tour ; rien n'est relu ni reconverti. Rend {rang: valeur}."""
    plages = [(s, 0, int(s["n"])) for s in sources]
    return _valeurs_aux_rangs(plages, set(int(r) for r in rangs), float(mn), float(mx), executeur or _executeur_spark, max(2, int(k)), int(plafond))
