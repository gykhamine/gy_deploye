"""Descriptives d'une GROSSE colonne quantitative réparties par tranches de lignes — la même fonction avec ou sans Spark.

`plage_triee` (décorée `@par_lignes`, voir spark_taches.py) lit SA tranche de lignes dans le Parquet commun, en lecture seule, la convertit en nombres avec
les règles de `statistiques._reel` (vide, texte non numérique, NaN et infini → NaN), la trie et la dépose dans le dossier d'échange (disque commun, comme
l'entraînement réparti) ; le lot ne porte que des références.

Deux façons d'aller de là aux ~50 indicateurs de `statistiques.decrire_quanti`, selon la taille :

  1. `colonne_triee` rassemble les tranches (des suites déjà triées, qu'un tri stable fusionne presque sans coût) et `decrire_quanti` tourne sur le tableau
     obtenu : même fonction, mêmes valeurs, résultat identique bit à bit. Il faut la colonne entière en mémoire sur un seul nœud.
  2. `ColonneRepartie` (très grosses colonnes, `lignes_passe_repartie`) ne la rassemble JAMAIS. Chaque tranche renvoie, en plus de son fichier trié, un petit
     résumé (effectif, somme, moments centrés d'ordre 2, 3 et 4, extrêmes, somme des logarithmes et des inverses, nombre de valeurs distinctes) que
     `spark_moments.fusionner4` fusionne exactement ; les valeurs de rang (médiane, quartiles, percentiles, diagramme quantile-quantile, ogive) viennent de
     `spark_quantiles.valeurs_aux_rangs` sur les fichiers triés ; les effectifs (aberrantes, zéros, classes de l'histogramme) sont comptés par recherche
     dichotomique dans chaque fichier (`comptes`) ; les valeurs distinctes d'une grosse colonne se comptent par blocs de valeurs (`bloc_distincts`).
     `statistiques.decrire_quanti_resume` assemble le tout avec les mêmes clés que `decrire_quanti`. Rangs et effectifs sont EXACTS ; moyenne, variance,
     asymétrie, aplatissement, normalité, sommes et moyennes géométrique/harmonique sont égales à l'arrondi flottant près (≈ 1e-12 en relatif).

Ne pas confondre avec une simple moyenne/variance : ici rien n'est approché, et rien n'est réécrit des indicateurs eux-mêmes. Spark inactif, tombé ou en pause,
tout se fait ici, tranche après tranche.

Aucun import de Django au chargement : un worker l'importe pour exécuter les fonctions de tranche ; les tests purs passent `{"liste": [...]}` comme source.
"""
import math
from engine.i18n import t as _i18n_t, tf as _i18n_tf, td as _i18n_td  # noqa: F401
import time
import uuid
from pathlib import Path

import numpy as np

from . import spark_moments as sm
from .spark_taches import distribuable, par_lignes

PREFIXE = "desc_"
CAP_FREQ = 2000                  # une tranche qui a au plus ce nombre de valeurs distinctes renvoie sa table de fréquences (variables discrètes, peu de valeurs)
CAP_DISTINCTS_BLOCS = None       # plus de plafond : une variable discrète forcée garde sa table de fréquences, quel que soit le nombre de valeurs distinctes (None = illimité)


def _racine():
    from .reseau_distribue import _racine as racine
    return racine()


def _serie(source):
    """Colonne entière (tables empilées dans l'ordre, un groupe lu une seule fois) : pandas.Series, lue dans le Parquet commun sans rien écrire."""
    import pandas as pd
    if "liste" in source:          # essais et petits lots
        return pd.Series(source["liste"], dtype=object)
    from . import parquet_store
    from .models import TableDynamique
    morceaux = []
    for tid in source["tables"]:
        df = parquet_store.donnees_analytiques(TableDynamique.objects.get(pk=tid), colonnes=[source["slug"]], ecrire=False, identifiants=True)
        morceaux.append(df[source["slug"]] if source["slug"] in df.columns else pd.Series([None] * len(df), dtype=object))
    return pd.concat(morceaux, ignore_index=True)


def _reels(serie):
    """(tableau float64 — NaN pour ce que `statistiques._reel` écarte —, nombre de cellules renseignées)."""
    ok = serie.notna()
    if serie.dtype.kind in "fiub":
        return serie.to_numpy(dtype=float, na_value=np.nan), int(ok.sum())
    from .statistiques import _reel
    reels = [_reel(v) for v in serie]
    plein = sum(1 for v, r in zip(serie, ok) if r and not (isinstance(v, str) and not v.strip()))
    return np.array([np.nan if r is None else r for r in reels], dtype=float), plein


@par_lignes("statistiques.plage_triee")
def plage_triee(source, debut, fin):
    """Une tranche de lignes : valeurs triées déposées dans le dossier d'échange (les valeurs finies d'abord, triées ; ensuite NaN et infinis), et son résumé."""
    serie = _serie(source).iloc[debut:fin]
    x, plein = _reels(serie)
    ok = np.isfinite(x)
    fini = np.sort(x[ok])      # une copie : la colonne lue par pandas peut être en lecture seule
    racine = _racine()
    for ancien in racine.glob(PREFIXE + "*.npy"):      # une tranche que l'initiateur n'a jamais relue (délai dépassé) ne traîne pas
        if ancien.stat().st_mtime < time.time() - 3600:
            ancien.unlink(missing_ok=True)
    chemin = racine / f"{PREFIXE}{uuid.uuid4().hex}.npy"
    np.save(chemin, np.concatenate([fini, x[~ok]]))
    return {"fichier": str(chemin), "lignes": int(len(serie)), "plein": plein, **_resume(fini)}


def _resume(fini):
    """Résumé d'une tranche de valeurs finies TRIÉES : moments fusionnables, sommes, entiers ?, valeurs distinctes (et leurs effectifs si elles sont peu nombreuses)."""
    n = int(fini.size)
    sortie = {"n": n, "mom": sm.moments4(fini), "somme_log": None, "somme_inv": None, "entiers": bool(np.all(fini == np.floor(fini))) if n else True,
              "distincts": 0, "freq": None}
    if not n:
        return sortie
    if fini[0] > 0:
        sortie["somme_log"], sortie["somme_inv"] = float(np.log(fini).sum()), float((1.0 / fini).sum())
    debuts = np.concatenate([[0], np.flatnonzero(fini[1:] != fini[:-1]) + 1])
    sortie["distincts"] = int(debuts.size)
    if debuts.size <= CAP_FREQ:
        sortie["freq"] = {"v": fini[debuts].tolist(), "c": np.diff(np.concatenate([debuts, [n]])).tolist()}
    return sortie


def colonne_triee(source, total):
    """(tableau trié — valeurs finies puis NaN —, lignes lues, cellules renseignées) de la colonne `source` de `total` lignes. Lève si une tranche échoue."""
    parts = plage_triee(source, total)
    racine = _racine()
    chemins = [Path(p["fichier"]).resolve() for p in parts]
    chez_nous = [c for c in chemins if c.parent == racine]      # jamais lire ni supprimer ailleurs que dans le dossier d'échange
    try:
        if len(chez_nous) != len(chemins):
            raise ValueError(_i18n_t("rg2.spark_descriptives.1"))
        suites = [np.load(c) for c in chemins]
    finally:
        for c in chez_nous:
            c.unlink(missing_ok=True)
    s = np.concatenate(suites)
    s.sort(kind="stable")      # des suites déjà triées : fusion
    return s, sum(p["lignes"] for p in parts), sum(p["plein"] for p in parts)


# ── Très grosses colonnes : jamais rassemblées ──────────────────────────────────────────────────────────────────────

@distribuable("statistiques.comptes")
def comptes(source, seuils, bas, haut, nmax=60):
    """Une tranche triée ({"trie", "n"}) : pour chaque seuil, le nombre de valeurs strictement inférieures (`lt`) et inférieures ou égales (`le`) ; la plus petite valeur
    ≥ `bas` (`premier`), la plus grande ≤ `haut` (`dernier`), les `nmax` plus petites valeurs < `bas` et les `nmax` plus petites valeurs > `haut`."""
    from .spark_quantiles import ouvrir_triee
    x = ouvrir_triee(source)
    t = np.asarray(seuils, dtype=float)
    a, b = int(np.searchsorted(x, bas, "left")), int(np.searchsorted(x, haut, "right"))
    return {"lt": np.searchsorted(x, t, "left").tolist(), "le": np.searchsorted(x, t, "right").tolist(),
            "premier": float(x[a]) if a < len(x) else None, "dernier": float(x[b - 1]) if b > 0 else None,
            "bas": x[:min(a, nmax)].tolist(), "haut": x[b:b + nmax].tolist()}


@distribuable("statistiques.bloc_distincts")
def bloc_distincts(sources, lo, hi, avec_effectifs=False, cap=CAP_DISTINCTS_BLOCS):
    """Les valeurs comprises entre `lo` (inclus) et `hi` (exclu) de toutes les tranches triées (None = sans borne) : nombre de valeurs distinctes et, si
    `avec_effectifs` et pas plus de `cap` valeurs, leurs effectifs. Deux blocs ne partagent jamais une valeur : le total des distinctes est la somme des blocs."""
    from .spark_quantiles import ouvrir_triee
    morceaux = []
    for source in sources:
        x = ouvrir_triee(source)
        a = 0 if lo is None else int(np.searchsorted(x, lo, "left"))
        b = len(x) if hi is None else int(np.searchsorted(x, hi, "left"))
        if b > a:
            morceaux.append(np.array(x[a:b]))
    if not morceaux:
        return {"distincts": 0, "v": [], "c": []}
    v = np.sort(np.concatenate(morceaux), kind="stable")      # des suites déjà triées : fusion
    debuts = np.concatenate([[0], np.flatnonzero(v[1:] != v[:-1]) + 1])
    sortie = {"distincts": int(debuts.size), "v": None, "c": None}
    if avec_effectifs and (cap is None or debuts.size <= cap):
        sortie["v"], sortie["c"] = v[debuts].tolist(), np.diff(np.concatenate([debuts, [v.size]])).tolist()
    return sortie


class ColonneRepartie:
    """Une grosse colonne quantitative, lue, convertie et triée par tranches (`plage_triee`), décrite SANS la rassembler : voir l'en-tête du module.

        with ColonneRepartie({"tables": [...], "slug": "m"}, total) as col:
            genre = ...                       # col.lignes, col.plein, col.n, col.entiers, col.distincts_connu
            d = col.decrire(genre == "quanti_discrete")

    Les fichiers triés déposés dans le dossier d'échange sont supprimés en sortie du bloc `with`. Toute tranche, tout comptage en erreur lève : l'appelant garde alors son
    chemin habituel."""

    def __init__(self, source, total, executeur=None):
        from .spark_quantiles import _executeur_spark
        self._executeur = executeur or _executeur_spark
        self.fichiers = []
        try:
            parts = plage_triee(source, total)
            racine = _racine()
            self.fichiers = [Path(p["fichier"]).resolve() for p in parts]
            if any(c.parent != racine for c in self.fichiers):      # jamais lire ni supprimer ailleurs que dans le dossier d'échange
                self.fichiers = [c for c in self.fichiers if c.parent == racine]
                raise ValueError(_i18n_t("rg2.spark_descriptives.1"))
        except BaseException:
            self.liberer()
            raise
        self.sources = [{"trie": str(c), "n": int(p["n"])} for c, p in zip(self.fichiers, parts) if p["n"]]
        self.lignes, self.plein, self.n = sum(p["lignes"] for p in parts), sum(p["plein"] for p in parts), sum(p["n"] for p in parts)
        self.mom = sm.fusionner4([p["mom"] for p in parts])
        if self.mom["min"] is not None and self.mom["min"] == self.mom["max"]:      # colonne constante : aucun écart
            self.mom.update(moy=self.mom["min"], m2=0.0, m3=0.0, m4=0.0, variance=0.0 if self.n > 1 else None)
        self.entiers = all(p["entiers"] for p in parts)
        self._parts = parts
        self.freq = None                  # {valeur: effectif} si TOUTES les tranches ont peu de valeurs distinctes
        if all(p["freq"] is not None for p in parts):
            freq = {}
            for p in parts:
                for v, c in zip(p["freq"]["v"], p["freq"]["c"]):
                    freq[v] = freq.get(v, 0) + c
            self.freq = freq
        self.distincts_connu = len(self.freq) if self.freq is not None else None      # None : plus que CAP_FREQ dans une tranche (continue, sauf variable forcée)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.liberer()

    def liberer(self):
        for c in self.fichiers:
            c.unlink(missing_ok=True)

    def _lancer(self, nom, lots):
        sorties = self._executeur(nom, lots)
        for s in sorties:
            if not s["ok"]:
                raise RuntimeError(s["erreur"])
        return [s["valeur"] for s in sorties]

    def decrire(self, discrete=False, confiance=0.95):
        """Les clés de `statistiques.decrire_quanti` pour cette colonne (`discrete` : variable discrète, avec sa table de fréquences)."""
        from . import statistiques as _s
        from .spark_quantiles import valeurs_aux_rangs
        n, m = self.n, self.mom
        res = {"lignes": self.lignes, "mom": m}
        if n == 0:
            return _s.decrire_quanti_resume(res, discrete, confiance)
        blocs = self.freq is None            # les valeurs distinctes ne se déduisent pas des tranches : on les compte par blocs de valeurs
        decoupes = [n * j // max(2, len(self.sources)) for j in range(1, max(2, len(self.sources)))] if blocs else []
        val = valeurs_aux_rangs(self.sources, set(_s.rangs_quanti(n, m["m2"], discrete)) | set(decoupes), m["min"], m["max"], self._executeur)
        q1, q3 = _s.quartiles_resume(n, val)
        seuils = _s.seuils_quanti(n, m["min"], m["max"], q1, q3, discrete)
        bas, haut = seuils[_s.PORTE_BAS], seuils[_s.PORTE_HAUT]
        cs = self._lancer("statistiques.comptes", [{"args": [src, seuils, bas, haut, 60]} for src in self.sources])
        res.update({"val": val, "lt": [sum(c["lt"][i] for c in cs) for i in range(len(seuils))], "le": [sum(c["le"][i] for c in cs) for i in range(len(seuils))],
                    "premier_dedans": min((c["premier"] for c in cs if c["premier"] is not None), default=None),
                    "dernier_dedans": max((c["dernier"] for c in cs if c["dernier"] is not None), default=None),
                    "bas60": sorted(v for c in cs for v in c["bas"])[:60], "haut60": sorted(v for c in cs for v in c["haut"])[:60],
                    "somme_log": math.fsum(p["somme_log"] for p in self._parts if p["n"]) if m["min"] > 0 else None,
                    "somme_inv": math.fsum(p["somme_inv"] for p in self._parts if p["n"]) if m["min"] > 0 else None})
        if not blocs:
            valeurs = sorted(self.freq)
            res["distincts"], res["freq"] = len(valeurs), (valeurs, [self.freq[v] for v in valeurs])
        else:
            coupes = sorted({val[r] for r in decoupes})
            bornes = [None] + coupes + [None]
            bs = self._lancer("statistiques.bloc_distincts", [{"args": [self.sources, bornes[i], bornes[i + 1], bool(discrete), CAP_DISTINCTS_BLOCS]} for i in range(len(bornes) - 1)])
            res["distincts"] = sum(b["distincts"] for b in bs)
            if discrete:
                if any(b["v"] is None for b in bs):      # seulement si un plafond est réglé (CAP_DISTINCTS_BLOCS)
                    raise RuntimeError(_i18n_tf("rg2.spark_descriptives.2", v1=res['distincts']))
                res["freq"] = ([v for b in bs for v in b["v"]], [c for b in bs for c in b["c"]])
        return _s.decrire_quanti_resume(res, discrete, confiance)
