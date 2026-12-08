"""VALEURS VIDES : une seule politique pour toutes les pages d'analyse (statistiques, tests, séries, ANOVA, factorielles…).

Une valeur vide (None, NaN, texte blanc) ne doit jamais bloquer ni ralentir une analyse : elle est TOUJOURS ignorée, automatiquement, quel que soit le taux
(aucun seuil, aucune question). La transformation est VIRTUELLE : la base, la table et le fichier Parquet ne sont jamais touchés, l'analyse porte sur la copie
en mémoire. Un simple avis dit ce qui a été ignoré.

  • PORTÉE « colonne » (une seule colonne analysée) : les lignes où cette colonne est vide sont écartées pour l'analyse.
  • PORTÉE « table »   (plusieurs colonnes ensemble) : les lignes ayant au moins un vide parmi les colonnes analysées sont écartées.
    (Si toutes les lignes sont incomplètes, rien n'est écarté et chaque calcul n'ignore que ses propres vides.)

CONVENTION : on ne retire des lignes en amont (memoire(colonnes=…)) que si le calcul exige des lignes alignées (ANOVA, factorielles, tests appariés ou liés).
Quand chaque calcul sait écarter ses propres vides (descriptives, groupes de variables, échantillons indépendants), on ne passe pas `colonnes` :
chaque colonne garde toutes ses valeurs renseignées et affiche n (renseignées) et manquants (vides ou nulles).

Textes : i18n (clés « vides.* »). Le paramètre `vides` des anciennes API est accepté mais sans effet.
"""
from engine.i18n import tf

PORTEE_TABLE, PORTEE_COLONNE = "table", "colonne"
CHOIX = ("ignorer", "garder")
SEUIL_DEFAUT = 5.0


def est_vide(v) -> bool:
    """Cellule vide : None, NaN, texte blanc."""
    if v is None:
        return True
    if isinstance(v, str):
        return not v.strip()
    try:
        return v != v      # NaN
    except Exception:
        return False


def seuil() -> float:
    try:
        from django.conf import settings
        return max(0.0, float(getattr(settings, "VALEURS_VIDES_SEUIL_PCT", SEUIL_DEFAUT)))
    except (TypeError, ValueError, ImportError):
        return SEUIL_DEFAUT


def choix_de(q) -> str | None:
    """« vides=ignorer|garder » de la requête (None = pas encore de réponse de l'utilisateur)."""
    v = (q.get("vides") if hasattr(q, "get") else None) or None
    return v if v in CHOIX else None


class VidesAConfirmer(Exception):
    """Levée quand le taux de vides atteint le seuil et que l'utilisateur n'a pas encore répondu. `demandes` = [{portee, table, colonnes, vides, total, taux, message}]."""
    def __init__(self, demandes):
        self.demandes = demandes
        super().__init__(demandes[0]["message"] if demandes else "")


def portee_de(nb_colonnes: int) -> str:
    return PORTEE_COLONNE if nb_colonnes == 1 else PORTEE_TABLE


def _fmt(taux: float) -> str:
    return f"{taux:.2f}"


def evaluer(portee: str, table: str, colonnes: list[str], vides: int, total: int, choix: str | None = None) -> dict | None:
    """Décision pour un lot de lignes : toujours « ignorer » (automatique, sans seuil) s'il y a des vides ; None sinon. `choix` est ignoré (compatibilité)."""
    if not total or not vides:
        return None
    taux = vides / total * 100
    noms = ", ".join(colonnes)
    base = {"portee": portee, "table": table, "colonnes": list(colonnes), "vides": vides, "total": total, "taux": round(taux, 2)}
    if portee == PORTEE_COLONNE:
        avis = tf("vides.auto.colonne", v1=noms, v2=table, v3=vides, v4=total, v5=_fmt(taux))
    else:
        avis = tf("vides.auto.table", v1=table, v2=vides, v3=total, v4=_fmt(taux))
    return {**base, "action": "ignorer", "auto": True, "avis": avis}


def appliquer(lignes: list, slugs: list[str], table: str, noms_colonnes: dict | None = None, choix: str | None = None):
    """(indices_gardes | None, décision | None) pour des `lignes` (dicts) et les colonnes `slugs`. None = tout garder. Une colonne entièrement vide est exclue du calcul."""
    n = len(lignes)
    utiles = [s for s in slugs if any(not est_vide(l.get(s)) for l in lignes)]
    if not n or not utiles:
        return None, None
    portee = portee_de(len(utiles))
    garder = [i for i, l in enumerate(lignes) if not any(est_vide(l.get(s)) for s in utiles)]
    dec = evaluer(portee, table, [(noms_colonnes or {}).get(s, s) for s in utiles], n - len(garder), n, choix)
    if dec and dec["action"] == "ignorer" and garder:
        return garder, dec
    return None, dec


def reponse_a_confirmer(e: VidesAConfirmer) -> dict:
    """Corps JSON renvoyé au navigateur (HTTP 200) : tout le texte est déjà traduit côté serveur."""
    return {"vides_a_confirmer": {"titre": tf("vides.titre"), "ignorer": tf("vides.btn.ignorer"), "garder": tf("vides.btn.garder"),
                                   "demandes": e.demandes, "message": "\n".join(d["message"] for d in e.demandes)}}
