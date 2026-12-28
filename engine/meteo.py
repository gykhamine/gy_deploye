"""Analyse météorologique (module pur, stdlib) : types de mesures, contrôle des bornes, synthèse journalière."""
import math
import statistics as st
import unicodedata
from datetime import date

# cle: (libellé, unité, min plausible, max plausible, agrégat du jour, mots reconnus dans le nom de colonne)
MESURES = {
    "temperature": ("Température", "°C", -90, 60, "moyenne", ("temperature", "temp")),
    "humidite": ("Humidité relative", "%", 0, 100, "moyenne", ("humidite", "humidity", "hygro")),
    "pluie": ("Précipitations", "mm", 0, 2000, "somme", ("pluie", "precipitation", "pluviometrie", "rain")),
    "vent": ("Vitesse du vent", "km/h", 0, 410, "moyenne", ("vent", "wind")),
    "pression": ("Pression", "hPa", 850, 1090, "moyenne", ("pression", "pressure")),
}


def _simple(texte):
    return unicodedata.normalize("NFKD", str(texte)).encode("ascii", "ignore").decode().lower()


def proposer(colonnes):
    """{mesure: slug} d'après les noms [(slug, nom)] : début de mot reconnu ; la personne peut corriger."""
    choix = {}
    for cle, infos in MESURES.items():
        for slug, nom in colonnes:
            mots = "".join(c if c.isalnum() else " " for c in _simple(nom)).split()
            if slug not in choix.values() and any(m.startswith(k) for m in mots for k in infos[5]):
                choix[cle] = slug
                break
    return choix


def _nombre(v):
    try:
        x = float(str(v).strip().replace(",", "."))
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def _jour(v):
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        return None


def analyser(lignes, col_date, choix):
    """lignes = [{slug: valeur}] ; choix = {mesure: slug}. Les valeurs hors bornes sont écartées et comptées, les vides ignorés."""
    res = {}
    for cle, slug in choix.items():
        nom, unite, mini, maxi, agregat, _ = MESURES[cle]
        jours, rejetees, sans_date = {}, 0, 0
        for ligne in lignes:
            brut = ligne.get(slug)
            if brut in (None, ""):
                continue
            x, j = _nombre(brut), _jour(ligne.get(col_date))
            if x is None or not mini <= x <= maxi:
                rejetees += 1
            elif j is None:
                sans_date += 1
            else:
                jours.setdefault(j, []).append(x)
        ordre = sorted(jours)
        serie = [sum(jours[j]) if agregat == "somme" else st.fmean(jours[j]) for j in ordre]
        r = {"libelle": nom, "unite": unite, "agregat": agregat, "rejetees": rejetees, "sans_date": sans_date,
             "jours": [j.isoformat() for j in ordre], "valeurs": [round(v, 2) for v in serie], "anomalies": [], "tendance_par_jour": None}
        if serie:
            brutes = [x for v in jours.values() for x in v]
            r.update(mesures=len(brutes), minimum=min(brutes), maximum=max(brutes), moyenne=round(st.fmean(serie), 2), total=round(sum(serie), 2))
        if len(serie) >= 7:
            if agregat != "somme":   # la pluie est trop asymétrique pour un seuil à 2 écarts types
                m, e = st.fmean(serie), st.stdev(serie)
                r["anomalies"] = [i for i, v in enumerate(serie) if e and abs(v - m) > 2 * e]
            r["tendance_par_jour"] = round(st.linear_regression([j.toordinal() for j in ordre], serie).slope, 4)
        if cle == "pluie" and serie:
            suite = record = 0
            for i, (j, v) in enumerate(zip(ordre, serie)):
                if v >= 1:
                    suite = 0
                else:
                    suite = suite + 1 if suite and (j - ordre[i - 1]).days == 1 else 1
                record = max(record, suite)
            r.update(jours_de_pluie=sum(v >= 1 for v in serie), secheresse_max=record)
        res[cle] = r
    return res
