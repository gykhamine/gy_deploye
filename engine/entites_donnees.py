"""ENTITÉS : l'ANALYSTE désigne la colonne qui encode les identifiants des entités (consommateur, client, patient, compte…) ; le logiciel ne devine rien.
Sur cette colonne il compte les occurrences de chaque identifiant et le nombre RÉEL d'entités : 30 000 lignes dont 3 identifiants = 3 entités, pas 30 000.
Pas de colonne désignée = table ordinaire. La colonne choisie est toujours analysée telle quelle (aucun filtre de type ni de forme : c'est l'analyste qui sait).
Module sans Django (la lecture de la table est dans `analyser_table`, qui ne lève jamais d'erreur). Textes affichés : traduits par l'appelant (i18n).

Sortie : {lignes, colonne: None | {slug, nom, lignes_renseignees, lignes_sans_valeur, entites, moyenne, mediane, minimum, maximum, une_seule_ligne, part_premiere,
  part_dix_pourcent, tranches: [{cle, entites, lignes}], segments: [{cle: occasionnel|regulier|fidele, bas, haut, entites, lignes, part_entites, part_lignes}], top: [{valeur, lignes, part}]}}."""
import logging
from collections import Counter

_log = logging.getLogger(__name__)

# Types qui ne peuvent pas porter d'identifiants (fichiers, listes, calculs) : absents du sélecteur.
TYPES_NON_CHOISISSABLES = frozenset({"fichier", "image", "video", "audio", "document", "json", "choix_multiple", "colonne", "formule", "constante", "texte_long"})
TOP = 10


def _norm(v):
    """Valeur normalisée (texte sans espaces autour, 12.0 -> « 12 ») ; None si vide, liste ou booléen."""
    if v is None or isinstance(v, (list, tuple, set, dict, bytes, bool)):
        return None
    if isinstance(v, float):
        if v != v:
            return None
        return str(int(v)) if v.is_integer() else repr(v)
    s = str(v).strip()
    return s or None


def _tranches(comptes):
    sortie = []
    for cle, bas, haut in (("1", 1, 1), ("2-5", 2, 5), ("6-20", 6, 20), ("21-100", 21, 100), ("101+", 101, None)):
        lot = [c for c in comptes if c >= bas and (haut is None or c <= haut)]
        if lot:
            sortie.append({"cle": cle, "entites": len(lot), "lignes": int(sum(lot))})
    return sortie


def _segments(comptes):
    """Occasionnels / réguliers / fidèles : le nombre de lignes par entité (de 1 au maximum observé) est coupé en trois bandes de même largeur
    (maximum 15 -> 1 à 5, 6 à 10, 11 à 15). Une bande sans entité n'est pas listée."""
    m = max(comptes)
    b1, b2 = -(-m // 3), -(-2 * m // 3)
    d, n = len(comptes), sum(comptes)
    sortie = []
    for cle, bas, haut in (("occasionnel", 1, b1), ("regulier", b1 + 1, b2), ("fidele", b2 + 1, m)):
        lot = [c for c in comptes if bas <= c <= haut]
        if lot:
            sortie.append({"cle": cle, "bas": bas, "haut": haut, "entites": len(lot), "lignes": int(sum(lot)),
                           "part_entites": round(len(lot) / d * 100, 1), "part_lignes": round(sum(lot) / n * 100, 1)})
    return sortie


def analyser_colonne(slug, nom, valeurs, total):
    """Fiche d'entités de la colonne désignée ; None si elle n'a aucune valeur. `valeurs` = toutes les valeurs, vides comprises."""
    norm = [x for x in map(_norm, valeurs) if x is not None]
    n = len(norm)
    if not n:
        return None
    compteur = Counter(norm)
    d = len(compteur)
    comptes = sorted(compteur.values(), reverse=True)
    milieu = len(comptes) // 2
    mediane = comptes[milieu] if len(comptes) % 2 else (comptes[milieu - 1] + comptes[milieu]) / 2
    dix = max(1, -(-d // 10))
    return {"slug": slug, "nom": nom, "lignes_renseignees": n, "lignes_sans_valeur": max(0, total - n), "entites": d, "moyenne": round(n / d, 2),
            "mediane": mediane, "minimum": comptes[-1], "maximum": comptes[0], "une_seule_ligne": sum(1 for c in comptes if c == 1),
            "part_premiere": round(comptes[0] / n * 100, 2), "part_dix_pourcent": round(sum(comptes[:dix]) / n * 100, 2), "tranches": _tranches(comptes), "segments": _segments(comptes),
            "top": [{"valeur": v, "lignes": c, "part": round(c / n * 100, 2)} for v, c in compteur.most_common(TOP)]}


def colonnes_choisissables(table, exclus=()):
    """[{slug, nom}] des colonnes que l'analyste peut désigner."""
    return [{"slug": c.slug, "nom": c.nom} for c in table.champs.order_by("ordre", "id")
            if c.slug not in exclus and str(c.type_champ or "").lower() not in TYPES_NON_CHOISISSABLES]


def analyser_table(table, exclus=()):
    """{lignes, colonne} pour la colonne désignée sur `table` (fichier Parquet, liste noire déjà écartée, comme l'analyse exploratoire) ;
    colonne = None sans désignation, ou si la colonne a disparu / est masquée. None si la table est illisible."""
    try:
        slug = (getattr(table, "colonne_identifiants", "") or "").strip()
        champ = next((c for c in table.champs.all() if c.slug == slug), None) if slug else None
        if champ is None or slug in exclus:
            return {"lignes": 0, "colonne": None}
        from . import parquet_store
        df = parquet_store.donnees_analytiques(table)
        total = len(df)
        if slug not in df.columns:
            return {"lignes": total, "colonne": None}
        objets = df[slug].astype(object)
        return {"lignes": total, "colonne": analyser_colonne(slug, champ.nom, objets.where(objets.notna(), None).tolist(), total)}
    except Exception:
        _log.exception("entités illisibles (table %s)", getattr(table, "id", None))
        return None
