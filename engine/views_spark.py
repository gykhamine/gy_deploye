"""Page super-admin « Calcul distribué (Spark) » : configure GYSpark pour le serveur hôte et les serveurs de secours, montre
l'état, les erreurs remontées par les serveurs et permet un essai de bout en bout (même fonction sur chaque serveur).

Même règle que la page Cluster (voir views_cluster.py), élargie à l'agent à qui le droit « spark » est confié (Employés > Droits) : session
seulement (une clé API Bearer est refusée), chaque modification entre dans la blockchain système sans aucun secret (empreinte seulement).

Ici rien ne demande de redémarrage : `spark_config.json` est relu dès qu'il change (spark_distribution.config).
"""
from engine.i18n import t, tf
from concurrent.futures import ThreadPoolExecutor
from functools import wraps

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from . import delegation, spark_config, spark_distribution, spark_taches, spark_tunnel
from .models import BlocSysteme, MembreEntreprise
import json
from .views_erreur import reponse_erreur


def _corps(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _peut_spark(user):
    """Le super-administrateur Django, ou un AGENT à qui le droit « spark » a été confié (Employés > Droits). Un administrateur
    d'entreprise qui n'est pas super-administrateur n'y accède pas : le droit se délègue, il ne s'élargit pas tout seul."""
    if user.is_superuser:
        return True
    membre = MembreEntreprise.objects.filter(utilisateur=user).first()
    return bool(membre and membre.role == "agent" and delegation.a_pouvoir(membre, "spark"))


def _spark_requis(vue, page=False):
    """Même règle que la page Cluster (SESSION seulement, jamais une clé API Bearer), élargie à l'agent délégué (voir _peut_spark)."""
    @wraps(vue)
    def enveloppe(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{settings.LOGIN_URL}?next={request.path}") if page else JsonResponse({"erreur": t("engine/views_cluster.py:g:31:111")}, status=401)
        if not _peut_spark(request.user) or request.META.get("HTTP_AUTHORIZATION", "").startswith("Bearer "):
            return reponse_erreur(request, 403, message=t("engine/views_cluster.py:g:33:42")) if page else JsonResponse({"erreur": t("engine/views_cluster.py:g:33:115")}, status=403)
        return vue(request, *args, **kwargs)
    return enveloppe


def vue_spark(request):
    return render(request, "engine/spark.html", {"noeud": getattr(settings, "CLUSTER_NOEUD", "")})


vue_spark = _spark_requis(ensure_csrf_cookie(vue_spark), page=True)


def _bloquants(cfg):
    """Ce qui rendrait l'activation inutile ou dangereuse : vérifié AVANT d'enregistrer une configuration active."""
    erreurs = []
    version, absent = spark_distribution.gyspark_version()
    if absent:
        erreurs.append(absent)
    if cfg["session"] == "connect" and cfg["hote"]["adresse"] and not cfg.get("automatique", True):   # en automatique, rien ne tourne encore : le superviseur démarre Spark après l'activation
        r = spark_config.sonder_port(cfg["hote"]["adresse"], cfg["hote"]["port_connect"])
        if not r.get("ok"):
            erreurs.append(tf("engine/views_spark.py:hote_injoignable", v1=r.get("erreur")))
    return erreurs


@_spark_requis
def api_spark_config(request):
    actuelle = spark_config.charger(settings.BASE_DIR)
    if request.method == "GET":
        return JsonResponse({"config": spark_config.masquer(actuelle), "noeud": getattr(settings, "CLUSTER_NOEUD", ""),
                             "avertissements": spark_config.avertissements(actuelle)})
    if request.method != "POST":
        return JsonResponse({"erreur": t("engine/views_spark.py:methode")}, status=405)
    corps = _corps(request)
    nouvelle, erreurs = spark_config.valider(spark_config.fusionner_secrets(corps.get("config") or {}, actuelle))
    if erreurs:
        return JsonResponse({"erreurs": erreurs}, status=400)
    if nouvelle["actif"] and not actuelle["actif"] and not corps.get("forcer"):
        bloquants = _bloquants(nouvelle)
        if bloquants:   # on n'active pas une distribution qui ne pourrait pas répondre
            return JsonResponse({"erreurs": bloquants, "forcable": True}, status=400)
    return _enregistrer(request, nouvelle)


def _enregistrer(request, nouvelle):
    """Écrit la configuration validée et l'inscrit dans la blockchain système (empreinte seulement, jamais le secret)."""
    enregistree = spark_config.sauvegarder(nouvelle, settings.BASE_DIR)
    BlocSysteme.enregistrer(request.user, "spark_config", {
        "empreinte": spark_config.empreinte(enregistree), "version": enregistree["version"], "actif": enregistree["actif"],
        "noeud": getattr(settings, "CLUSTER_NOEUD", "")})
    return JsonResponse({"ok": True, "version": enregistree["version"], "actif": enregistree["actif"],
                         "avertissements": spark_config.avertissements(enregistree)})


@_spark_requis
@require_POST
def api_spark_activer(request):
    """Interrupteur de la page : active ou désactive Spark tout de suite, sans toucher au reste de la configuration. Activé, TOUT ce qui est
    déclaré distribuable passe par Spark (tunnel : engine/spark_tunnel.py) sans que le code des analyses change ; désactivé, tout s'exécute ici
    comme avant. Mêmes contrôles et même inscription dans la blockchain système que l'enregistrement complet."""
    corps = _corps(request)
    actuelle = spark_config.charger(settings.BASE_DIR)
    nouvelle, erreurs = spark_config.valider({**actuelle, "actif": bool(corps.get("actif"))})
    if erreurs:
        return JsonResponse({"erreurs": erreurs}, status=400)
    if nouvelle["actif"] and not actuelle["actif"] and not corps.get("forcer"):
        bloquants = _bloquants(nouvelle)
        if bloquants:
            return JsonResponse({"erreurs": bloquants, "forcable": True}, status=400)
    if nouvelle["actif"] == actuelle["actif"]:
        return JsonResponse({"ok": True, "actif": actuelle["actif"], "version": actuelle["version"],
                             "avertissements": spark_config.avertissements(actuelle)})
    return _enregistrer(request, nouvelle)


def _sonde_rapide(s):
    return {**s, **spark_config.sonder_port(s["adresse"], s["port"], timeout=2)}


@_spark_requis
@require_GET
def api_spark_etat(request):
    cfg = spark_config.charger(settings.BASE_DIR)
    h = cfg["hote"]
    serveurs = ([{"role": "hote", "nom": h["nom"] or h["adresse"], "adresse": h["adresse"], "port": h["port_connect"]}] if h["adresse"] else []) + \
               [{"role": "secours", "nom": s["nom"], "adresse": s["adresse"], "port": s["port_connect"]} for s in cfg["secours"]]
    with ThreadPoolExecutor(max_workers=max(1, len(serveurs))) as ex:
        sondes = list(ex.map(_sonde_rapide, serveurs))
    version, erreur = spark_distribution.gyspark_version()
    return JsonResponse({"gyspark": {"version": version, "erreur": erreur}, "serveurs": sondes,
                         "global": spark_distribution.etat_global(), "actif": cfg["actif"], "tunnel": spark_tunnel.etat()})


@_spark_requis
@require_POST
def api_spark_tester(request):
    """Teste UN serveur GYSpark avant enregistrement : port ouvert, puis vraie requête, version du serveur."""
    corps = _corps(request)
    adresse, port = str(corps.get("adresse") or "").strip(), corps.get("port")
    if not spark_config._hote_ok(adresse) or not spark_config._port_ok(port):
        return JsonResponse({"ok": False, "erreur": t("engine/views_spark.py:adresse_invalide")})
    return JsonResponse(spark_distribution.sonder_spark(adresse, int(port)))


@_spark_requis
@require_GET
def api_spark_scripts(request):
    """Fichiers de mise en place (jamais le secret : un marqueur à remplacer) — l'administrateur les copie sur les serveurs."""
    cfg = spark_config.charger(settings.BASE_DIR)
    return JsonResponse({"scripts": spark_config.generer_scripts(cfg)})


@_spark_requis
@require_POST
def api_spark_essai(request):
    """Essai de bout en bout : la MÊME fonction d'essai sur plusieurs lots. Rend, pour chaque lot, le serveur qui l'a
    exécuté, la durée, et l'erreur éventuelle AVEC sa trace : c'est ce qui permet de voir sur la page pourquoi un worker
    ne suit pas (code absent, version de Python différente…). `echouer` provoque une erreur exprès pour la vérifier."""
    corps = _corps(request)
    n = max(1, min(int(corps.get("lots") or 4), 64))
    echouer = bool(corps.get("echouer"))
    lots = [{"args": [list(range(k * 10, k * 10 + 10))], "kwargs": {"echouer": echouer and k == n - 1}} for k in range(n)]
    try:
        sorties = spark_taches.executer("essai.somme", lots)
    except Exception as exc:
        return JsonResponse({"ok": False, "erreur": spark_distribution.message_court(exc)})
    return JsonResponse({"ok": all(s["ok"] for s in sorties), "ou": sorties[0]["ou"] if sorties else "local",
                         "initiateur": spark_distribution.noeud(),
                         "lots": [{"ok": s["ok"], "noeud": s["noeud"], "decline_par": s.get("decline_par", ""), "ms": round(s["ms"], 1), "erreur": s["erreur"], "trace": s["trace"],
                                   "somme": (s["valeur"] or {}).get("somme") if s["ok"] else None} for s in sorties]})


@_spark_requis
@require_GET
def api_spark_fonctions(request):
    """Les fonctions distribuables (liste blanche) : nom public et fonction réelle."""
    return JsonResponse({"fonctions": [{"nom": n, "chemin": c} for n, c in sorted(spark_taches.FONCTIONS.items())]})
