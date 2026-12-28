"""TÂCHE DÉCLENCHÉE PAR UN FORMULAIRE : choisir, pour une table, la tâche lancée à chaque enregistrement (formulaire client ou agent).

  GET  /api/tables/<id>/tache-declenchee/    tâche actuelle + tâches de l'entreprise + textes (dans la langue de l'utilisateur)
  POST /api/tables/<id>/tache-declenchee/    {"tache_id": 12} ou {"tache_id": null} (aucune)

CHOISIR la tâche est ouvert à l'administrateur et aux agents (pas au client, rôle « lecteur », en lecture seule) : seule la DÉFINITION d'une tâche
(création, édition du script Python, régénération) est réservée à l'administrateur (_interdit_non_superuser, page Tâches) ; utiliser une tâche
que l'administrateur a créée est légitime pour tous. Le lancement est celui des tâches conditionnelles (declencheurs.declencher_depuis_formulaire).
"""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .i18n import t, tf
from .models import TableDynamique, TachePlanifiee
from .taches_droits import interdite
from .views import _entreprise_courante, _interdit_lecteur

TEXTES = ("libelle", "aide", "aucune")


def _txt(cle, **kw):
    return tf(f"engine/formulaire_tache:{cle}", **kw) if kw else t(f"engine/formulaire_tache:{cle}")


@login_required
@require_http_methods(["GET", "POST"])
def api_tache_declenchee(request, table_id):
    refus = _interdit_lecteur(request)
    if refus:
        return refus
    entreprise = _entreprise_courante(request)
    table = get_object_or_404(TableDynamique, id=table_id, entreprise=entreprise)
    message = ""
    if request.method == "POST":
        try:
            corps = json.loads(request.body or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({"erreur": _txt("err_requete")}, status=400)
        identifiant = corps.get("tache_id") if isinstance(corps, dict) else None
        tache = None
        if identifiant not in (None, ""):
            tache = TachePlanifiee.objects.filter(id=identifiant, entreprise=entreprise).first() if str(identifiant).isdigit() else None
            if tache is None or interdite(tache, request.user, entreprise):
                return JsonResponse({"erreur": _txt("err_tache")}, status=404)
        table.tache_declenchee = tache
        table.save(update_fields=["tache_declenchee"])
        message = _txt("ok", v1=tache.nom) if tache else _txt("ok_aucune")
    taches = TachePlanifiee.objects.filter(entreprise=entreprise).order_by("nom")
    return JsonResponse({"actuelle": table.tache_declenchee_id, "taches": [{"id": x.id, "nom": x.nom} for x in taches],
                         "textes": {c: _txt(c) for c in TEXTES}, "message": message})
