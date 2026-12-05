"""Analyse exploratoire d'une table pour le PDF des synthèses : les mêmes chiffres que les cartes du sous-onglet « Analyse exploratoire » de la page
Données (index_1.js, construireStatsColonnes) — valeurs renseignées, cases vides, valeurs nulles, taux de remplissage, valeurs aberrantes basses / hautes
(règle de Tukey : au-delà de Q1 − 1,5·IQR ou de Q3 + 1,5·IQR) et plage normale. Les lignes de la liste noire sont écartées, comme à l'écran.

Aucune limite : toutes les lignes et toutes les colonnes sont analysées. Module sans Django : `statistiques_colonnes` reçoit des listes de valeurs ;
`analyser_table` lit la table (fichier Parquet, liste noire déjà écartée) et ne lève jamais d'erreur."""
import logging
import math

_log = logging.getLogger(__name__)
TYPES_NUMERIQUES = ("nombre", "decimal", "pourcentage", "montant")      # seuls ces champs ont des valeurs aberrantes (comme à l'écran)


def valeur_vide(v):
    """Même règle qu'à l'écran : None, liste vide ou texte blanc."""
    if v is None:
        return True
    if isinstance(v, (list, tuple, set, dict)):
        return len(v) == 0
    if hasattr(v, "tolist") and not isinstance(v, (str, bytes)):      # tableau numpy
        try:
            return len(v.tolist()) == 0 if isinstance(v.tolist(), list) else False
        except Exception:
            return False
    if isinstance(v, str):
        return v.strip() == ""
    return False


def nombre_ou_none(v):
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        n = float(v) if isinstance(v, (int, float)) else float(str(v).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _quantile(tries, q):
    pos = (len(tries) - 1) * q
    bas, haut = math.floor(pos), math.ceil(pos)
    return tries[bas] + (tries[haut] - tries[bas]) * (pos - bas)


def aberrantes(valeurs):
    """(nb basses, nb hautes, borne basse, borne haute) ; (0, 0, None, None) s'il y a moins de 4 valeurs numériques ou un écart interquartile nul."""
    nombres = sorted(n for n in (nombre_ou_none(v) for v in valeurs) if n is not None)
    if len(nombres) < 4:
        return 0, 0, None, None
    q1, q3 = _quantile(nombres, 0.25), _quantile(nombres, 0.75)
    iqr = q3 - q1
    if not iqr > 0:
        return 0, 0, None, None
    bas_b, haut_b = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return sum(1 for n in nombres if n < bas_b), sum(1 for n in nombres if n > haut_b), bas_b, haut_b


def formater_borne(n):
    return ("%.6f" % n).rstrip("0").rstrip(".") if n is not None else ""


def statistiques_colonnes(valeurs, numerique):
    """{total, remplies, vides, nulles, pct, aberrantes: None | (basses, hautes, borne basse, borne haute)} d'une colonne."""
    valeurs = list(valeurs)
    total = len(valeurs)
    vides = sum(1 for v in valeurs if valeur_vide(v))
    nulles = sum(1 for v in valeurs if v is None)
    remplies = total - vides
    pct = int(remplies / total * 100 + 0.5) if total else 0      # arrondi « au plus proche, 0,5 vers le haut » comme Math.round
    return {"total": total, "remplies": remplies, "vides": vides, "nulles": nulles, "pct": pct,
            "aberrantes": aberrantes(valeurs) if numerique else None}


def analyser_table(table):
    """(nombre de lignes analysées, nombre de lignes de la liste noire, [(champ, statistiques)]) ; None si la table est illisible."""
    try:
        from .. import parquet_store
        champs = list(table.champs.order_by("ordre", "id"))
        df = parquet_store.donnees_analytiques(table)
        total = len(df)
        sortie = []
        for c in champs:
            if c.slug in df.columns:
                objets = df[c.slug].astype(object)
                valeurs = objets.where(objets.notna(), None).tolist()
            else:
                valeurs = [None] * total
            sortie.append((c, statistiques_colonnes(valeurs, str(c.type_champ or "").lower() in TYPES_NUMERIQUES)))
        return total, len(parquet_store.ids_liste_noire(table)), sortie
    except Exception:
        _log.exception("analyse exploratoire illisible (table %s)", getattr(table, "id", None))
        return None
