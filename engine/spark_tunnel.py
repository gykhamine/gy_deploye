"""Tunnel Spark transparent : quand la distribution est active, les analyses passent par Spark SANS que leur code soit réécrit.

Principe. Le code des analyses (engine/views_statistiques.py, views_series.py, views_geo.py, views_analyses.py et tout ce qu'elles appellent)
reste EXACTEMENT tel qu'il est. Ce middleware s'insère à l'endroit où Django s'apprête à appeler la vue (`process_view`) :

  1. l'initiateur a déjà tout fait en amont (session, droits, vues autorisées de l'agent, journal d'audit, SIEM) : rien de cela n'est déporté ;
  2. il met à jour les fichiers Parquet des tables concernées (seul nœud qui écrit), puis envoie à Spark un lot qui ne porte QUE la requête
     (adresse, paramètres, identifiant de l'utilisateur, langue) — aucune donnée, aucun jeton, aucune clé API ;
  3. un nœud exécute la MÊME vue, avec le même code et la même base, en lecture seule (base : garde de spark_taches ; Parquet : parquet_store.lecture_seule) ;
  4. la réponse revient à l'initiateur, qui la rend au navigateur ; les réponses du middleware (audit, SIEM) s'appliquent comme avant.

Les vues qui ÉCRIVENT en base (KPI : `spark_taches.ECRITURES_TUNNEL`) voyagent aussi : leur worker a le droit d'écrire dans la base commune (jamais dans les
fichiers Parquet) ; un seul nœud exécute la tâche, donc personne n'écrit à côté. Même chose pour la corrélation SIEM (`siem.correlations`, voir `correlations()`).

Dans tous les autres cas la vue s'exécute ici, comme avant : Spark inactif ou en pause, clé API (Bearer), utilisateur non connecté, route non
déclarée, panne ou lenteur de Spark, erreur 5xx du worker, ou vue de LECTURE qui se met à écrire (le worker ne peut pas : la route est alors mise de côté
10 minutes et la page Spark dit pourquoi). Rien n'est jamais calculé deux fois : un nœud qui n'est pas un worker rend la main sans calculer.

Ajouter une analyse : une entrée dans `spark_taches.ANALYSES_TUNNEL` (nom de l'URL) et, si elle accepte POST, dans METHODES ; son libellé dans les
catalogues (clé `engine/spark_tunnel.py:route:<nom>`). Une vue qui écrit va dans `ECRITURES_TUNNEL` (son worker écrit en base) ; sinon elle reste en lecture seule.
"""
import json
from engine.i18n import t as _i18n_t, tf as _i18n_tf, td as _i18n_td  # noqa: F401
from engine.i18n import t as _gt, tf as _gtf, tfr as _gtfr, tl as _gtl  # noqa: E402,F401  # i18n-p7
import logging
import re
import time
from urllib.parse import parse_qs

from engine.i18n import t

from . import spark_taches
from .spark_taches import ANALYSES_TUNNEL
from engine.i18n import t as _gt  # noqa: E402

logger = logging.getLogger("engine.spark")

METHODES = {"api_geo_analyse": ("GET", "POST"), "api_recalculer_kpi": ("POST",)}      # les autres : GET seulement
DELAI_MINI_S = 120               # une analyse entière est un lot : plus long qu'un petit calcul de colonne
SUSPENSION_S = 600               # une route dont la vue écrit en base reste ici ce temps-là
TAILLE_MAX_REQUETE = 1_000_000   # octets de corps acceptés pour voyager
MAX_TABLES = 100
MARQUE_LOCAL = "tunnel_local"

_suspendues: dict = {}           # nom de route -> {"jusqu_a": horodatage, "raison": texte}
_REF = re.compile(r"(?<![\w:])(\d{1,9}):[A-Za-z_]")


# ── Routes mises de côté (la vue écrit : seul l'initiateur peut le faire) ────────────────────────────────

def suspendre(nom, raison):
    _suspendues[nom] = {"jusqu_a": time.time() + SUSPENSION_S, "raison": str(raison)[:240]}


def raison_suspension(nom) -> str:
    s = _suspendues.get(nom)
    if not s:
        return ""
    if s["jusqu_a"] <= time.time():
        _suspendues.pop(nom, None)
        return ""
    return s["raison"]


def etat() -> list:
    """Pour la page Spark : chaque analyse qui passe par le tunnel, et la raison pour laquelle elle reste ici le cas échéant."""
    lignes = [{"nom": n, "libelle": t(f"engine/spark_tunnel.py:route:{n}"), "methodes": list(METHODES.get(n, ("GET",))),
               "suspendue": raison_suspension(n)} for n in ANALYSES_TUNNEL]
    lignes.append({"nom": "siem_correlations", "libelle": t("engine/spark_tunnel.py:route:siem_correlations"), "methodes": ["SIEM"], "suspendue": ""})
    return lignes


# ── Côté initiateur ──────────────────────────────────────────────────────────────────────────────────────

def ids_tables(kwargs, requete, corps) -> list:
    """Identifiants de tables cités par la requête (adresse, `tables=`, références « id:colonne », corps JSON) : leurs fichiers Parquet sont
    mis à jour par l'initiateur avant l'envoi. Un identifiant en trop ne coûte qu'une vérification de fraîcheur."""
    ids = set()
    if str(kwargs.get("table_id", "")).isdigit():
        ids.add(int(kwargs["table_id"]))
    if str(kwargs.get("kpi_id", "")).isdigit():      # un KPI lit sa table source (et son groupe)
        ids.update(_tables_du_kpi(int(kwargs["kpi_id"])))
    for cle, valeurs in parse_qs(requete or "").items():
        for v in valeurs:
            if cle == "tables":
                ids.update(int(x) for x in v.split(",") if x.strip().isdigit())
            ids.update(int(m) for m in _REF.findall(v))
    texte = corps.decode("utf-8", "replace") if isinstance(corps, (bytes, bytearray)) else str(corps or "")
    ids.update(int(m) for m in _REF.findall(texte))
    try:
        donnees = json.loads(texte) if texte.strip() else {}
        brutes = donnees.get("tables") if isinstance(donnees, dict) else None
        ids.update(int(x) for x in (brutes or []) if isinstance(x, (int, str)) and str(x).isdigit())
    except ValueError:
        pass
    return sorted(ids)[:MAX_TABLES]


def _tables_du_kpi(kpi_id) -> list:
    try:
        from .models import IndicateurKPI
        from .vue_groupe import ids_groupe
        kpi = IndicateurKPI.objects.select_related("table_source").filter(pk=kpi_id).first()
        return list(ids_groupe(kpi.table_source)) if kpi else []
    except Exception:
        return []


def a_du_travail(nom, kwargs) -> bool:
    """Lister les KPI d'une table ou en ouvrir un ne coûte que s'il y a un KPI périmé à recalculer : sinon, rien à répartir, la vue reste ici."""
    if nom not in ("api_kpis", "api_kpi_detail"):
        return True
    try:
        from . import kpi as calcul_kpi
        from .metadata import empreinte_donnees
        from .models import IndicateurKPI, TableDynamique
        if nom == "api_kpis":
            table = TableDynamique.objects.filter(pk=kwargs.get("table_id")).first()
            return bool(table and calcul_kpi.kpis_a_recalculer(table))
        kpi = IndicateurKPI.objects.select_related("table_source").filter(pk=kwargs.get("kpi_id")).first()
        return bool(kpi and not kpi.kpi_a_jour(empreinte_donnees(kpi.table_source)))
    except Exception:
        return False


def construire_lot(request, kwargs) -> dict | None:
    """Le lot : uniquement la requête et l'identité de l'utilisateur. None = la requête ne voyage pas."""
    corps = request.body if request.method == "POST" else b""
    if len(corps) > TAILLE_MAX_REQUETE:
        return None
    return {"methode": request.method, "chemin": request.path, "requete": request.META.get("QUERY_STRING", ""),
            "corps": corps.decode("utf-8", "replace"), "type_contenu": request.META.get("CONTENT_TYPE", ""),
            "utilisateur": request.user.pk, "ip": request.META.get("REMOTE_ADDR", ""), "hote": request.get_host(),
            "langue": getattr(request, "langue", "") or "", "tables": ids_tables(kwargs, request.META.get("QUERY_STRING", ""), corps)}


def _rafraichir_fichiers(ids):
    from . import parquet_store
    from .models import TableDynamique
    for table in TableDynamique.objects.filter(id__in=ids):
        parquet_store.rafraichir_fichiers(table)


def se_repartit_elle_meme(request, nom, kwargs) -> bool:
    """Analyse qui répartit SES lignes (`@par_lignes`) sur une grosse table : elle reste sur l'initiateur, qui répartit les tranches entre les nœuds.
    Envoyée entière à UN worker, elle n'aurait rien réparti : même code, même résultat, mais sur un seul nœud."""
    if nom not in spark_taches.ANALYSES_REPARTIES:
        return False
    try:
        from . import statistiques_donnees
        from .models import TableDynamique
        ids = ids_tables(kwargs, request.META.get("QUERY_STRING", ""), b"")
        return statistiques_donnees.sera_distribuee(list(TableDynamique.objects.filter(id__in=ids)))
    except Exception:
        return False


def doit_voyager(request, nom, kwargs=None) -> bool:
    """Toutes les conditions pour que CETTE requête passe par Spark (hors lot)."""
    if nom not in ANALYSES_TUNNEL or request.method not in METHODES.get(nom, ("GET",)):
        return False
    if nom in spark_taches.ANALYSES_REPARTIES and se_repartit_elle_meme(request, nom, kwargs or {}):
        return False
    if getattr(request, "_spark_tunnel_travail", False) or raison_suspension(nom):
        return False
    utilisateur = getattr(request, "user", None)
    if utilisateur is None or not utilisateur.is_authenticated:
        return False
    # Clé API (Bearer) : le lot ne porte que l'identifiant de l'utilisateur qu'elle a authentifié, jamais la clé ; contrôle de la clé, audit et SIEM restent
    # sur l'initiateur et aucune vue d'analyse ne lit `request._cle_api` : la requête voyage comme celle d'une session.
    if nom == "api_geo_analyse" and request.method == "POST" and b"empreinte_seule" in request.body:   # simple contrôle de fraîcheur : rien à répartir
        return False
    return a_du_travail(nom, kwargs or {})


def reponse_de(valeur, noeud):
    if valeur.get("fichier"):      # réponse déposée par le worker : relue sur le disque commun, rendue en flux, puis supprimée
        from pathlib import Path
        from django.http import FileResponse
        from .reseau_distribue import _racine
        chemin = Path(valeur["fichier"]).resolve()
        if _racine() not in chemin.parents:
            raise ValueError(_i18n_t("rg2.spark_descriptives.1"))
        reponse = FileResponse(open(chemin, "rb"), status=valeur["statut"], content_type=valeur["type"])
        reponse._resource_closers.append(lambda: chemin.unlink(missing_ok=True))
        for cle, v in (valeur.get("entetes") or {}).items():
            reponse[cle] = v
        reponse["X-Spark-Noeud"] = noeud
        return reponse
    from django.http import HttpResponse
    reponse = HttpResponse(valeur["corps"], status=valeur["statut"], content_type=valeur["type"])
    reponse["X-Spark-Noeud"] = noeud
    return reponse


def repondre(request, kwargs):
    """HttpResponse venue d'un worker, ou None : la vue s'exécute alors ici, comme avant."""
    nom = request.resolver_match.url_name if getattr(request, "resolver_match", None) else ""
    if not doit_voyager(request, nom, kwargs):
        return None
    from . import spark_distribution as sd
    cfg = sd.config()
    if not cfg["actif"] or sd.pause_en_cours():
        return None
    lot = construire_lot(request, kwargs)
    if lot is None:
        return None
    _rafraichir_fichiers(lot["tables"])
    sorties = spark_taches.executer(f"tunnel.{nom}", [{"args": [lot]}], max(cfg["limites"]["delai_s"], DELAI_MINI_S), forcer=True)
    s = sorties[0]
    if not s["ok"]:
        if "PermissionError" in s["erreur"]:      # la vue écrit en base : le worker n'a pas le droit, l'initiateur le fait seul
            suspendre(nom, s["erreur"])
        return None
    v = s["valeur"]
    if not isinstance(v, dict) or v.get(MARQUE_LOCAL) or v.get("statut", 500) >= 500:
        return None      # exécuté ici par repli (déjà compté), ou erreur serveur d'un worker : la vue refait le travail, l'erreur d'origine remonte comme avant
    return reponse_de(v, s["noeud"])


class SparkTunnelMiddleware:
    """À placer EN DERNIER dans MIDDLEWARE : son `process_view` s'exécute alors après tous les contrôles des autres middlewares."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        try:
            return repondre(request, view_kwargs)
        except Exception:      # le tunnel ne doit JAMAIS empêcher une analyse de s'exécuter
            logger.exception(_gt("rg6.msg.106"))
            return None


# ── Côté worker : la MÊME vue, en lecture seule ─────────────────────────────────────────────────────────────

def requete(lot):
    """Exécutée par un worker (nom public `tunnel.<analyse>`). Rend {statut, type, corps}. Sur l'initiateur (repli local de `executer`),
    ne calcule rien : le middleware laisse alors la vue s'exécuter normalement, une seule fois."""
    if not spark_taches._prepare:
        return {MARQUE_LOCAL: True}
    from django.contrib.auth import get_user_model
    from django.test.client import RequestFactory
    from django.urls import resolve

    from . import parquet_store
    from .i18n import utiliser_langue

    cible = resolve(lot["chemin"])
    if cible.url_name not in ANALYSES_TUNNEL:      # même liste blanche des deux côtés : un chemin venu d'ailleurs ne lance jamais autre chose
        raise LookupError(_gtf("engine/spark_tunnel.py:253:27", v1=(cible.url_name)))
    url = lot["chemin"] + (f"?{lot['requete']}" if lot["requete"] else "")
    usine = RequestFactory()
    if lot["methode"] == "POST":
        req = usine.post(url, data=lot["corps"], content_type=lot["type_contenu"] or "application/json")
    else:
        req = usine.get(url)
    if lot.get("hote"):
        req.META["HTTP_HOST"] = lot["hote"]
    req.META["REMOTE_ADDR"] = lot.get("ip") or "127.0.0.1"
    req.user = get_user_model().objects.get(pk=lot["utilisateur"], is_active=True)
    req.langue = utiliser_langue(lot.get("langue") or "")
    req._spark_tunnel_travail = True
    with parquet_store.lecture_seule():
        reponse = cible.func(req, *cible.args, **cible.kwargs)
        genre = reponse.get("Content-Type", "")
        if getattr(reponse, "streaming", False) or not genre.startswith("application/json"):
            return _deposer(reponse, genre)      # fichier, export, flux fini : déposé dans le dossier d'échange commun, l'initiateur le relit
        return {"statut": reponse.status_code, "type": genre, "corps": reponse.content.decode("utf-8")}


def _deposer(reponse, genre):
    """Réponse non JSON ou en flux (finie) : le worker l'écrit dans le dossier d'échange (disque commun), le lot ne porte que le chemin."""
    import uuid
    from .reseau_distribue import _racine
    racine = _racine()
    for ancien in racine.glob("*.reponse"):      # un fichier que l'initiateur n'a jamais relu (délai dépassé) ne traîne pas
        if ancien.stat().st_mtime < time.time() - 3600:
            ancien.unlink(missing_ok=True)
    chemin = racine / f"{uuid.uuid4().hex}.reponse"
    with open(chemin, "wb") as f:
        for morceau in (reponse.streaming_content if getattr(reponse, "streaming", False) else [reponse.content]):
            f.write(bytes(morceau) if isinstance(morceau, (bytes, bytearray, memoryview)) else str(morceau).encode("utf-8"))
    return {"statut": reponse.status_code, "type": genre, "fichier": str(chemin),
            "entetes": {k: reponse.get(k) for k in ("Content-Disposition", "Content-Encoding", "Cache-Control") if reponse.get(k)}}


# ── Corrélation SIEM : calculée ET écrite (alertes, blockchain, incident) par le worker ─────────────────────

def correlations():
    """Étape « correlations » du cycle SIEM. Le worker lit l'audit, calcule les règles et émet les alertes. S'il échoue ou si Spark ne répond pas,
    l'étape est refaite ICI : la surveillance ne s'arrête jamais (les alertes sont dédoublonnées dans le cache partagé, rien n'est émis deux fois)."""
    from . import siem_correlation
    from . import spark_distribution as sd
    cfg = sd.config()
    if not cfg["actif"] or sd.pause_en_cours():
        return siem_correlation.surveiller_correlations()
    s = spark_taches.executer("siem.correlations", [{"args": []}], max(cfg["limites"]["delai_s"], DELAI_MINI_S), forcer=True)[0]
    if s["ok"]:
        return None      # exécutée par un worker, ou déjà ici par repli de `executer`
    if s["ou"] != "local":      # erreur propre au worker (code absent, nœud en défaut) : on refait ici
        return siem_correlation.surveiller_correlations()
    raise RuntimeError(s["erreur"])      # échec local : même erreur qu'avant pour le cycle
