"""STATISTIQUES GROUPÉES — DÉTAIL (AJOUT : rien de `statistiques_groupes.py` n'est modifié ni remplacé).

Les analyses groupées existantes (corrélations, KMO, V de Cramér, MANOVA…) restent telles quelles. Ce module y ajoute, sous la clé `detail`
de chaque analyse, la même profondeur que les statistiques individuelles :

  continues            descriptives COMPLÈTES de chaque variable (les mêmes que la vue individuelle : `statistiques.decrire_quanti`).
  qualitatives         descriptives complètes de chaque variable (`statistiques.decrire_quali`) + tableaux croisés détaillés des paires les plus liées
                       (effectifs, % en ligne, % en colonne, résidus standardisés ajustés, cellules qui s'écartent le plus de l'indépendance).
  continues_par_quali  pour chaque variable : descriptives complètes DE CHAQUE GROUPE, tableau d'ANOVA, ANOVA de Welch (variances inégales),
                       comparaisons deux à deux (Welch, Mann-Whitney, g de Hedges, intervalle de confiance, p ajustés de Holm).

Module pur : numpy + les fonctions déjà présentes dans `statistiques` / `statistiques_groupes` (une seule implémentation de chaque test).
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from engine.i18n import t as _t, tf

from . import statistiques as _s
from . import statistiques_groupes as _g
from . import statistiques_lois as L

MAX_DETAIL = 20           # variables détaillées (comme MAX_VARIABLES du module groupé)
MAX_CROISEMENTS = 10      # paires qualitatives détaillées (les plus liées)
MAX_PAIRES_GROUPES = 66   # comparaisons deux à deux gardées par variable (les plus significatives d'abord)
MAX_CELLULES = 6          # cellules les plus atypiques listées par croisement


def _fm(x):
    return _s._fmt(x, 3)


# ── Continues entre elles ────────────────────────────────────────────────────
def _decrire(v: dict) -> dict:
    return {"nom": v["nom"], "table": v.get("table"), **_s.decrire_quanti(v["valeurs"], v["genre"] == "quanti_discrete")}


def _detail_continues(variables: list) -> dict:
    cols = [v for v in variables if _s.est_quanti(v["genre"])][:MAX_DETAIL]
    return {"variables": [_decrire(v) for v in cols]}


# ── Qualitatives entre elles ─────────────────────────────────────────────────
def _decrire_quali(v: dict) -> dict:
    d = _s.decrire_quali(v["valeurs"], v["genre"] == "quali_ordinale", v.get("ordre"))
    return {"nom": v["nom"], "table": v.get("table"), **d}


def _croisement(a: dict, b: dict) -> dict | None:
    cr = _g._croiser([_s.etiquette(x) for x in a["valeurs"]], [_s.etiquette(x) for x in b["valeurs"]])
    if cr is None:
        return None
    ma, mb, T, n = cr
    lig, col = T.sum(axis=1), T.sum(axis=0)
    E = np.outer(lig, col) / n
    with np.errstate(divide="ignore", invalid="ignore"):
        den = np.sqrt(E * (1 - lig / n)[:, None] * (1 - col / n)[None, :])
        R = np.where(den > 0, (T - E) / den, 0.0)     # résidus standardisés ajustés : |R| > 2 ≈ écart notable à l'indépendance
    cellules = sorted(((float(R[i, j]), i, j) for i in range(len(ma)) for j in range(len(mb))), key=lambda c: -abs(c[0]))[:MAX_CELLULES]
    return {"a": a["nom"], "b": b["nom"], "n": int(n), "lignes": ma, "colonnes": mb,
            "effectifs": T.astype(int).tolist(),
            "pct_lignes": (T / lig[:, None] * 100).tolist(), "pct_colonnes": (T / col[None, :] * 100).tolist(),
            "attendus": E.tolist(), "residus": R.tolist(),
            "cellules_faibles_pct": float((E < 5).sum() / E.size * 100), "attendu_min": float(E.min()),
            "atypiques": [{"ligne": ma[i], "colonne": mb[j], "residu": r, "effectif": int(T[i, j]), "attendu": float(E[i, j]),
                           "sens": "sur" if r > 0 else "sous"} for r, i, j in cellules if abs(r) >= 2]}


def _detail_qualitatives(variables: list, res: dict) -> dict:
    cols = [v for v in variables if not _s.est_quanti(v["genre"]) and v["genre"] != "date"][:MAX_DETAIL]
    par_nom = {v["nom"]: v for v in cols}
    croisements = []
    for p in (res.get("paires") or []):                    # déjà triées par V décroissant
        if len(croisements) >= MAX_CROISEMENTS:
            break
        a, b = par_nom.get(p.get("a")), par_nom.get(p.get("b"))
        if a is None or b is None:
            continue
        c = _croisement(a, b)
        if c is not None:
            c.update({"v": p.get("valeur"), "p": p.get("p"), "p_ajuste": p.get("p_ajuste")})
            croisements.append(c)
    return {"variables": [_decrire_quali(v) for v in cols], "croisements": croisements}


# ── Continues par qualitative ────────────────────────────────────────────────
def _welch_anova(grp: dict) -> dict | None:
    """ANOVA de Welch : comparaison des moyennes sans supposer des variances égales."""
    k = len(grp)
    n = np.array([g.size for g in grp.values()], dtype=float)
    m = np.array([g.mean() for g in grp.values()])
    v = np.array([g.var(ddof=1) for g in grp.values()])
    if k < 2 or (v <= 0).any() or (n < 2).any():
        return None
    w = n / v
    W = w.sum()
    mw = (w * m).sum() / W
    lam = (((1 - w / W) ** 2) / (n - 1)).sum()
    f = ((w * (m - mw) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) / (k * k - 1) * lam)
    d2 = (k * k - 1) / (3 * lam)
    return {"f": float(f), "ddl": [float(k - 1), float(d2)], "p": _g._p_f(f, k - 1, d2)}


def _comparer(x: np.ndarray, y: np.ndarray) -> dict | None:
    nx, ny = x.size, y.size
    vx, vy = float(x.var(ddof=1)), float(y.var(ddof=1))
    d = float(x.mean() - y.mean())
    se2 = vx / nx + vy / ny
    out = {"difference": d, "n_a": int(nx), "n_b": int(ny)}
    if se2 > 0:
        se = math.sqrt(se2)
        t = d / se
        df = se2 ** 2 / ((vx / nx) ** 2 / (nx - 1) + (vy / ny) ** 2 / (ny - 1))
        marge = _s._t_crit(df, 0.95) * se
        out.update({"t": t, "ddl": float(df), "p": float(_s._p_t(t, df, "different")), "ic": [d - marge, d + marge]})
    else:
        out.update({"t": None, "ddl": None, "p": None, "ic": None})
    sp2 = ((nx - 1) * vx + (ny - 1) * vy) / (nx + ny - 2)
    if sp2 > 0:
        out["g"] = d / math.sqrt(sp2) * (1 - 3 / (4 * (nx + ny) - 9))      # g de Hedges (d de Cohen corrigé du biais des petits échantillons)
    else:
        out["g"] = None
    tout = np.concatenate([x, y])
    N = tout.size
    r = _s._rangs(tout)
    U = float(r[:nx].sum() - nx * (nx + 1) / 2)
    sig2 = nx * ny / 12.0 * ((N + 1) - _s._corr_ex(tout, None) / (N * (N - 1)))
    out["superiorite"] = U / (nx * ny)      # probabilité qu'une valeur du groupe A dépasse une valeur du groupe B (0,5 = aucune différence)
    out["mw_p"] = float(_s._p_z((U - nx * ny / 2) / math.sqrt(sig2), "different")) if sig2 > 0 else None
    return out


def _force_g(g):
    if g is None:
        return None
    a = abs(g)
    return _t("sg.d.force.negligeable") if a < 0.2 else _t("sg.d.force.petit") if a < 0.5 else _t("sg.d.force.moyen") if a < 0.8 else _t("sg.d.force.grand")


def _variable_par_groupe(c: dict, etiq: list, maxg: int, groupe_nom: str) -> dict | None:
    b = _g._reels(c["valeurs"])
    idx = [i for i in range(len(etiq)) if b[i] is not None and etiq[i] is not None]
    cpt = Counter(etiq[i] for i in idx)
    mod = sorted(m for m, e in cpt.items() if e >= 2)
    if not 2 <= len(mod) <= maxg:
        return None
    brut = {m: [b[i] for i in idx if etiq[i] == m] for m in mod}
    grp = {m: np.array(v, dtype=float) for m, v in brut.items()}
    discrete = c["genre"] == "quanti_discrete"
    sortie = {"nom": c["nom"], "groupes": [{"nom": m, **_s.decrire_quanti(brut[m], discrete)} for m in mod]}
    try:
        ssb, ssw, d1, d2, f, pv = _s._anova(grp)
        sst = ssb + ssw
        sortie["anova"] = [{"source": "entre", "ss": ssb, "ddl": d1, "ms": ssb / d1, "f": f, "p": pv},
                           {"source": "intra", "ss": ssw, "ddl": d2, "ms": ssw / d2},
                           {"source": "total", "ss": sst, "ddl": d1 + d2}]
    except ValueError:      # variance nulle dans tous les groupes
        sortie["anova"] = None
    sortie["welch"] = _welch_anova(grp)
    paires = []
    for i, u in enumerate(mod):
        for w in mod[i + 1:]:
            cmp_ = _comparer(grp[u], grp[w])
            if cmp_ is not None:
                paires.append({"a": u, "b": w, **cmp_})
    for cle, ajuste in (("p", "p_ajuste"), ("mw_p", "mw_p_ajuste")):
        for q, pa in zip(paires, _g._holm([q[cle] for q in paires])):
            q[ajuste] = pa
    for q in paires:
        q["force"] = _force_g(q["g"])
        q["significatif"] = q["p_ajuste"] is not None and q["p_ajuste"] < 0.05
    paires.sort(key=lambda q: (q["p_ajuste"] is None, q["p_ajuste"] if q["p_ajuste"] is not None else 1.0))
    sortie["comparaisons"] = paires[:MAX_PAIRES_GROUPES]
    sortie["n_comparaisons"] = len(paires)
    sig = [q for q in paires if q["significatif"]]
    if sig:
        q = sig[0]
        sortie["lecture"] = [tf("sg.d.lec.paire", v1=c["nom"], v2=q["a"], v3=q["b"], v4=_fm(q["difference"]), v5=str(_s._p_fmt(q["p_ajuste"])), v6=len(sig), v7=len(paires))]
    else:
        sortie["lecture"] = [tf("sg.d.lec.aucune", v1=c["nom"], v2=groupe_nom)]
    return sortie


def _detail_par_quali(variables: list, groupe: dict) -> dict:
    cols = [c for c in variables if _s.est_quanti(c["genre"]) and c is not groupe][:MAX_DETAIL]
    etiq = [_s.etiquette(v) for v in groupe["valeurs"]]
    maxg = _s.LIMITES["groupes"]
    res = [r for r in (_variable_par_groupe(c, etiq, maxg, groupe["nom"]) for c in cols) if r is not None]
    return {"groupe": groupe["nom"], "variables": res}


# ── Point d'entrée ───────────────────────────────────────────────────────────
def detail(mode: str, variables: list, groupe: dict | None, res: dict) -> dict:
    """Détail ajouté à une analyse groupée déjà calculée (`res`) ; ne modifie pas `res`."""
    if mode == "continues":
        return _detail_continues(variables)
    if mode == "qualitatives":
        return _detail_qualitatives(variables, res)
    return _detail_par_quali(variables, groupe)
