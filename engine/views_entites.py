"""ENTITÉS : /api/tables/<id>/entites/ — la colonne des identifiants d'entités est DÉSIGNÉE par l'analyste (TableDynamique.colonne_identifiants) ; la rubrique
« Entités identifiées » de l'analyse exploratoire compte, sur cette colonne, les occurrences et le nombre réel d'entités (engine/entites_donnees.py).
  GET   -> {colonne_choisie, colonnes: [{slug, nom}] (choix possibles), peut_choisir, lignes, colonne: fiche | null}
  POST  {"slug": "<colonne>" | ""}  -> désigne (ou retire) la colonne ; réservé aux membres qui peuvent modifier (ni lecteur ni agent).
Les colonnes masquées ne sont ni listées ni lues ; un agent (qui ne voit que ses lignes) n'a pas cette rubrique : les chiffres de la table entière lui seraient trompeurs."""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from engine.i18n import t
from . import entites_donnees
from .models import MembreEntreprise, TableDynamique
from .views_transformation import _champs_masques_pour, _entreprise_courante, _interdit_table_non_exposee


@login_required
@require_http_methods(["GET", "POST"])
def api_entites(request, table_id):
    entreprise = _entreprise_courante(request)
    table = get_object_or_404(TableDynamique, id=table_id, entreprise=entreprise)
    refus = _interdit_table_non_exposee(request, table)
    if refus is not None:
        return refus
    membre = MembreEntreprise.objects.filter(utilisateur=request.user, entreprise=entreprise).first()
    if membre is None or membre.role == "agent":
        return JsonResponse({"restreint": True, "colonne": None, "colonnes": [], "peut_choisir": False, "colonne_choisie": ""})
    masques = set(_champs_masques_pour(membre, table))
    peut = membre.role != "lecteur"
    possibles = entites_donnees.colonnes_choisissables(table, masques)
    if request.method == "POST":
        if not peut:
            return JsonResponse({"erreur": t("entites.refus.lecteur")}, status=403)
        try:
            slug = str((json.loads(request.body or b"{}") or {}).get("slug") or "").strip()
        except ValueError:
            return JsonResponse({"erreur": t("entites.erreur.requete")}, status=400)
        if slug and slug not in {c["slug"] for c in possibles}:
            return JsonResponse({"erreur": t("entites.erreur.colonne")}, status=400)
        table.colonne_identifiants = slug
        table.save(update_fields=["colonne_identifiants"])
    resultat = entites_donnees.analyser_table(table, exclus=masques) or {"lignes": 0, "colonne": None}
    return JsonResponse({**resultat, "colonne_choisie": table.colonne_identifiants or "", "colonnes": possibles, "peut_choisir": peut})
