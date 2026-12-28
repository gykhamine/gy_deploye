"""TÂCHES LANCÉES PAR UN KPI : choisir la tâche déclenchée quand le KPI entre en alerte/danger, et celle déclenchée quand il atteint son objectif.

  GET  /api/kpis/<id>/taches-declenchees/    tâches actuelles + tâches de l'entreprise + textes (dans la langue de l'utilisateur)
  POST /api/kpis/<id>/taches-declenchees/    {"alerte": 12, "objectif": null} — seules les clés envoyées changent ; null = aucune tâche

Même règle que la tâche d'un formulaire (views_formulaire_tache.py) : CHOISIR la tâche est ouvert à l'administrateur et aux agents (pas au client, en lecture
seule) ; seule la définition d'une tâche (script Python, page Tâches) est réservée à l'administrateur. Lancement : declencheurs.declencher_depuis_kpi.
(Le choix de l'action de chaque alerte SIEM est dans views_siem.api_siem_actions ; celui des alertes des autres pages — géolocalisations, vision,
seuils de lignes, agenda, sorties d'espèces, recommandations, dépôts à vérifier — est api_alertes_actions ci-dessous, voir alertes_actions.py.)
"""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .i18n import t, tf
from .taches_droits import interdite
from .models import IndicateurKPI, TableDynamique, TachePlanifiee
from .views import _entreprise_courante, _interdit_lecteur

TEXTES = ("kpi_libelle_alerte", "kpi_libelle_objectif", "kpi_aide", "aucune")
EVENEMENTS = {"alerte": "tache_alerte", "objectif": "tache_objectif"}


def _txt(cle, **kw):
    return tf(f"engine/declencheur_tache:{cle}", **kw) if kw else t(f"engine/declencheur_tache:{cle}")


@login_required
@require_http_methods(["GET", "POST"])
def api_kpi_taches_declenchees(request, kpi_id):
    refus = _interdit_lecteur(request)
    if refus:
        return refus
    entreprise = _entreprise_courante(request)
    kpi = get_object_or_404(IndicateurKPI, id=kpi_id, entreprise=entreprise)
    message = ""
    if request.method == "POST":
        try:
            corps = json.loads(request.body or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({"erreur": _txt("err_requete")}, status=400)
        if not isinstance(corps, dict):
            return JsonResponse({"erreur": _txt("err_requete")}, status=400)
        champs = []
        for evenement, attribut in EVENEMENTS.items():
            if evenement not in corps:
                continue
            identifiant, tache = corps.get(evenement), None
            if identifiant not in (None, ""):
                tache = TachePlanifiee.objects.filter(id=identifiant, entreprise=entreprise).first() if str(identifiant).isdigit() else None
                if tache is None or interdite(tache, request.user, entreprise):
                    return JsonResponse({"erreur": _txt("err_tache")}, status=404)
            setattr(kpi, attribut, tache)
            champs.append(attribut)
            message = _txt(f"kpi_ok_{evenement}", v1=tache.nom) if tache else _txt(f"kpi_ok_{evenement}_aucune")
        if champs:
            kpi.save(update_fields=champs)
    taches = TachePlanifiee.objects.filter(entreprise=entreprise).order_by("nom")
    return JsonResponse({"alerte": kpi.tache_alerte_id, "objectif": kpi.tache_objectif_id,
                         "taches": [{"id": x.id, "nom": x.nom} for x in taches],
                         "textes": {c: _txt(c) for c in TEXTES}, "message": message})


TEXTES_ALERTES = ("alertes_titre", "alertes_aide", "alertes_alerte", "alertes_tache", "alertes_portee", "alertes_portee_table", "alertes_portee_toutes")


def _tache_de(entreprise, identifiant):
    """(tâche, erreur) : tâche de l'entreprise, ou None pour « aucune » ; erreur = True si l'identifiant ne désigne aucune tâche de l'entreprise."""
    if identifiant in (None, ""):
        return None, False
    tache = TachePlanifiee.objects.filter(id=identifiant, entreprise=entreprise).first() if str(identifiant).isdigit() else None
    return tache, tache is None


@login_required
@require_http_methods(["GET", "POST"])
def api_alertes_actions(request):
    """Tâche lancée à chaque alerte d'une page, type d'alerte par type d'alerte (administrateur et agents ; pas le client, en lecture seule).
      GET  ?source=geo[&table_id=12] → {"types": [{"type", "libelle", "tache_id"}], "taches": [...], "par_table": bool, "textes": {...}}
           avec table_id : les réglages propres à cette table ; sans : les réglages généraux de la source (toutes les tables).
      POST {"source": "geo", "type_alerte": "collision_prevue", "tache_id": 12 | null[, "table_id": 12]} — null = aucune tâche."""
    from . import alertes_actions as aa
    refus = _interdit_lecteur(request)
    if refus:
        return refus
    entreprise = _entreprise_courante(request)
    donnees = {}
    if request.method == "POST":
        try:
            donnees = json.loads(request.body or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({"erreur": _txt("err_requete")}, status=400)
        if not isinstance(donnees, dict):
            return JsonResponse({"erreur": _txt("err_requete")}, status=400)
    else:
        donnees = request.GET
    source = str(donnees.get("source") or "")[:30]
    if not aa.source_valide(source):
        return JsonResponse({"erreur": _txt("err_requete")}, status=400)
    par_table = aa.CATALOGUE[source]["par_table"]
    table = None
    identifiant_table = donnees.get("table_id")
    if identifiant_table not in (None, "", "null"):
        if not par_table or not str(identifiant_table).isdigit():
            return JsonResponse({"erreur": _txt("err_requete")}, status=400)
        table = TableDynamique.objects.filter(id=identifiant_table, entreprise=entreprise).first()
        if table is None:
            return JsonResponse({"erreur": _txt("err_requete")}, status=404)
    message = ""
    if request.method == "POST":
        type_alerte = str(donnees.get("type_alerte") or "")[:60]
        if not aa.type_valide(source, type_alerte):
            return JsonResponse({"erreur": _txt("err_requete")}, status=400)
        if source == "qrcode" and not request.user.is_superuser:
            return JsonResponse({"erreur": t("engine/taches:super_admin")}, status=403)
        tache, introuvable = _tache_de(entreprise, donnees.get("tache_id"))
        if introuvable or interdite(tache, request.user, entreprise):
            return JsonResponse({"erreur": _txt("err_tache")}, status=404)
        aa.definir(entreprise, source, type_alerte, tache, table)
        libelle = _txt(f"alerte_type:{source}:{type_alerte}")
        message = _txt("alertes_ok", v1=libelle, v2=tache.nom) if tache else _txt("alertes_ok_aucune", v1=libelle)
    choisies = aa.reglages_exacts(entreprise.id, source, table.id if table else None)
    taches = TachePlanifiee.objects.filter(entreprise=entreprise).order_by("nom")
    return JsonResponse({
        "source": source, "par_table": par_table, "table_id": table.id if table else None,
        "types": [{"type": x, "libelle": _txt(f"alerte_type:{source}:{x}"), "tache_id": choisies.get(x)} for x in aa.CATALOGUE[source]["types"]],
        "taches": [{"id": x.id, "nom": x.nom} for x in taches],
        "textes": {c: _txt(c) for c in TEXTES_ALERTES} | {"aucune": _txt("aucune")},
        "sources": {x: _txt(f"alertes_source_{x}") for x in aa.CATALOGUE}, "message": message})
