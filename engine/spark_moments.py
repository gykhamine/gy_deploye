"""Statistiques décomposables : chaque nœud calcule les moments de SA tranche de lignes (lue dans le fichier commun), l'initiateur fusionne.
Fusion exacte (Chan et al.) : le résultat est celui qu'on aurait sur la colonne entière. Quartiles/médianes/percentiles : non décomposables par fusion, ils sont exacts en plusieurs passes (spark_quantiles.py)."""
import math


def moments(valeurs):
    v = [float(x) for x in valeurs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    n = len(v)
    m = sum(v) / n if n else 0.0
    return {"n": n, "moy": m, "m2": sum((x - m) ** 2 for x in v), "min": min(v) if n else None, "max": max(v) if n else None}


def fusionner(parts):
    r = {"n": 0, "moy": 0.0, "m2": 0.0, "min": None, "max": None}
    for p in parts:
        if not p["n"]:
            continue
        n = r["n"] + p["n"]
        d = p["moy"] - r["moy"]
        r["m2"] += p["m2"] + d * d * r["n"] * p["n"] / n
        r["moy"] += d * p["n"] / n
        r["n"] = n
        r["min"] = p["min"] if r["min"] is None else min(r["min"], p["min"])
        r["max"] = p["max"] if r["max"] is None else max(r["max"], p["max"])
    r["variance"] = r["m2"] / (r["n"] - 1) if r["n"] > 1 else None
    return r


# ── Moments d'ordre 3 et 4 (asymétrie, aplatissement, normalité) : même principe, fusion exacte (Pébay) ─────────────────────────────

def moments4(x):
    """Résumé d'une tranche (`x` : tableau numpy de valeurs FINIES) : effectif, somme, moyenne et sommes centrées Σ(x−moy)², Σ(x−moy)³, Σ(x−moy)⁴, extrêmes."""
    n = int(x.size)
    if not n:
        return {"n": 0, "somme": 0.0, "moy": 0.0, "m2": 0.0, "m3": 0.0, "m4": 0.0, "min": None, "max": None}
    mn, mx = float(x.min()), float(x.max())
    moy = mn if mn == mx else float(x.mean())      # tranche constante : aucun écart (une moyenne arrondie de travers en créerait de faux)
    d = x - moy
    d2 = d * d
    return {"n": n, "somme": float(x.sum()), "moy": moy, "m2": float(d2.sum()), "m3": float((d2 * d).sum()), "m4": float((d2 * d2).sum()), "min": mn, "max": mx}


def fusionner4(parts):
    """Fusion exacte des résumés de `moments4` (formules de Pébay : le résultat est celui de la colonne entière, à l'arrondi flottant près).
    Rend les mêmes clés que `moments4`, plus `variance` (n−1)."""
    r = {"n": 0, "somme": 0.0, "moy": 0.0, "m2": 0.0, "m3": 0.0, "m4": 0.0, "min": None, "max": None}
    sommes = []
    for p in parts:
        if not p["n"]:
            continue
        sommes.append(p["somme"])
        na, nb = r["n"], p["n"]
        n = na + nb
        d = p["moy"] - r["moy"]
        m2a, m3a, m2b, m3b = r["m2"], r["m3"], p["m2"], p["m3"]
        r["m4"] += p["m4"] + d ** 4 * na * nb * (na * na - na * nb + nb * nb) / n ** 3 + 6 * d * d * (na * na * m2b + nb * nb * m2a) / n ** 2 + 4 * d * (na * m3b - nb * m3a) / n
        r["m3"] += p["m3"] + d ** 3 * na * nb * (na - nb) / n ** 2 + 3 * d * (na * m2b - nb * m2a) / n
        r["m2"] += p["m2"] + d * d * na * nb / n
        r["moy"] += d * nb / n
        r["n"] = n
        r["min"] = p["min"] if r["min"] is None else min(r["min"], p["min"])
        r["max"] = p["max"] if r["max"] is None else max(r["max"], p["max"])
    r["somme"] = math.fsum(sommes)
    r["variance"] = r["m2"] / (r["n"] - 1) if r["n"] > 1 else None
    return r
