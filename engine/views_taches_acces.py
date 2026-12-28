"""Accès aux tâches : entreprises (super-administrateur), agents (administrateur), tâche d'un individu au scan (super-administrateur)."""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .i18n import t
from .models import Enregistrement, Entreprise, MembreEntreprise, TableDynamique, TachePlanifiee
from .taches_partagees import affecter, entreprises_de
from .views import _entreprise_courante



def _corps(request):
    try:
        corps = json.loads(request.body or "{}")
    except ValueError:
        return {}
    return corps if isinstance(corps, dict) else {}


def _ids(valeur):
    return [int(i) for i in valeur if str(i).isdigit()] if isinstance(valeur, list) else None


@login_required
@require_http_methods(["GET", "POST"])
def api_tache_entreprises(request, tache_id):
    if not request.user.is_superuser:
        return JsonResponse({"erreur": t("engine/taches:refus")}, status=403)
    tache = get_object_or_404(TachePlanifiee, id=tache_id, entreprise=_entreprise_courante(request))
    toutes = Entreprise.objects.filter(saison_de__isnull=True).order_by("nom", "id")
    if request.method == "POST":
        ids = _ids(_corps(request).get("ids"))
        if not ids or not toutes.filter(id__in=ids).exists():
            return JsonResponse({"erreur": t("engine/taches:une_entreprise")}, status=400)
        affecter(tache, ids)
    else:
        ids = entreprises_de(tache)
    return JsonResponse({"elements": [{"id": e.id, "nom": e.nom, "coche": e.id in set(ids)} for e in toutes]})


@login_required
@require_http_methods(["GET", "POST"])
def api_tache_agents(request, tache_id):
    entreprise = _entreprise_courante(request)
    if not (request.user.is_superuser or MembreEntreprise.objects.filter(utilisateur=request.user, entreprise=entreprise, role="admin").exists()):
        return JsonResponse({"erreur": t("engine/taches:refus")}, status=403)
    tache = get_object_or_404(TachePlanifiee, id=tache_id, entreprise=entreprise)
    agents = list(MembreEntreprise.objects.filter(entreprise=entreprise, role="agent").select_related("utilisateur").order_by("utilisateur__username"))
    if request.method == "POST":
        ids = _ids(_corps(request).get("ids"))
        if ids is None:
            return JsonResponse({"erreur": t("engine/taches:refus")}, status=400)
        tache.agents_interdits = [a.utilisateur_id for a in agents if a.utilisateur_id not in ids]
        tache.save(update_fields=["agents_interdits"])
    return JsonResponse({"elements": [{"id": a.utilisateur_id, "nom": a.utilisateur.get_username(),
                                       "coche": a.utilisateur_id not in (tache.agents_interdits or [])} for a in agents]})


@login_required
@require_http_methods(["GET", "POST"])
def api_ligne_tache_qr(request, table_id, ligne_id):
    if not request.user.is_superuser:
        return JsonResponse({"erreur": t("engine/taches:refus")}, status=403)
    entreprise = _entreprise_courante(request)
    table = get_object_or_404(TableDynamique, id=table_id, entreprise=entreprise, est_table_membres=True)
    from .vue_groupe import enregistrements_vue
    ligne = get_object_or_404(enregistrements_vue(table), id=ligne_id)
    taches = TachePlanifiee.objects.filter(entreprise=entreprise).order_by("nom")
    if request.method == "POST":
        ident = _corps(request).get("tache_id")
        tache = None
        if ident not in (None, ""):
            tache = get_object_or_404(taches, id=ident if str(ident).isdigit() else 0)
        ligne.tache_qr = tache
        Enregistrement.objects.filter(id=ligne.id).update(tache_qr=tache)   # sans signaux : la ligne elle-même ne change pas
    return JsonResponse({"actuelle": ligne.tache_qr_id, "taches": [{"id": x.id, "nom": x.nom or f"#{x.id}"} for x in taches]})
