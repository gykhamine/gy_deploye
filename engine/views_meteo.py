"""Page Météo, sur le modèle de la géolocalisation : mêmes droits, lecture seule des données."""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from . import meteo, meteo_enligne, parquet_store
from .ratelimit import limiter
from .views_geo import _acces

DATES = ("date", "datetime")
NOMBRES = ("nombre", "decimal", "pourcentage")


@login_required
@ensure_csrf_cookie
def vue_meteo(request, table_id):
    table, _ls, entreprise, refus = _acces(request, table_id)
    if refus:
        return refus
    champs = list(table.champs.order_by("ordre", "id"))
    nombres = [(c.slug, c.nom) for c in champs if c.type_champ in NOMBRES]
    propose = meteo.proposer(nombres)
    return render(request, "engine/meteo.html", {
        "table": table, "dates": [c for c in champs if c.type_champ in DATES], "colonnes": nombres,
        "mesures": [(k, v[0], v[1], propose.get(k, "")) for k, v in meteo.MESURES.items()]})


@login_required
@require_http_methods(["POST"])
@limiter("meteo_analyse", max_appels=40, periode_secondes=60, methodes={"POST"})
def api_meteo_analyse(request, table_id):
    table, _ls, _entreprise, refus = _acces(request, table_id, api=True)
    if refus:
        return refus
    try:
        d = json.loads(request.body or "{}")
        champs = {c.slug: c.type_champ for c in table.champs.all()}
        col_date = d.get("date")
        choix = {k: v for k, v in (d.get("colonnes") or {}).items() if k in meteo.MESURES and champs.get(v) in NOMBRES}
    except (ValueError, AttributeError, TypeError):
        return JsonResponse({"erreur": "Demande illisible."}, status=400)
    if champs.get(col_date) not in DATES or not choix:
        return JsonResponse({"erreur": "Choisissez une colonne de date et au moins une mesure."}, status=400)
    return JsonResponse({"mesures": meteo.analyser(parquet_store.lignes_analytiques(table, None), col_date, choix)})


@login_required
@require_http_methods(["POST"])
@limiter("meteo_enligne", max_appels=20, periode_secondes=60, methodes={"POST"})
def api_meteo_prevision(request, table_id):
    _table, _ls, _entreprise, refus = _acces(request, table_id, api=True)
    if refus:
        return refus
    try:
        d = json.loads(request.body or "{}")
        return JsonResponse(meteo_enligne.obtenir(d.get("lat"), d.get("lon")))
    except meteo_enligne.ErreurMeteo as e:
        return JsonResponse({"erreur": str(e)}, status=400)
    except (ValueError, AttributeError):
        return JsonResponse({"erreur": "Demande illisible."}, status=400)
