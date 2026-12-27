"""Renvoie le contexte exact qui serait envoyé à l'IA, pour l'utiliser dans une IA externe."""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from . import agent, skills
from .inference import CAPTURE, ContexteCapture, MoteurInference
from .models import TableDynamique, DemandeAgent, DocumentGenere, TachePlanifiee
from .views._part_001 import _entreprise_courante
from .views._part_001 import _interdit_lecteur
from .views._part_001 import _interdit_non_superuser
from .views._part_001 import _interdit_non_proprietaire_tache


def _generer(request, ent, c):
    """Lance le même générateur que le bouton « Générer » ; la capture l'arrête avant l'appel IA."""
    genre, moteur = c.get("type"), MoteurInference(entreprise=ent)
    table = None
    if c.get("table_id"):
        table = get_object_or_404(TableDynamique, id=c["table_id"], entreprise=ent)
    elif c.get("table_slug"):
        table = get_object_or_404(TableDynamique, slug=c["table_slug"], entreprise=ent)
    description = (c.get("description") or "").strip()

    if genre in ("formule", "graphique"):
        from .metadata import contexte_pour_agent
        from .i18n import t
        cle = "engine/tasks.py:g:410:13" if genre == "formule" else "engine/tasks.py:g:449:13"
        contexte = contexte_pour_agent(table) if table else t(cle)
        f = moteur.generer_formule_calcul if genre == "formule" else moteur.generer_graphique_bi
        f(description, c.get("cible_type") or "colonne", contexte)
    elif genre == "couche":
        from .ontologie import contexte_pour_generation_couche
        moteur.generer_couche_ontologie(description, contexte_pour_generation_couche(ent))
    elif genre == "algo":
        moteur.generer_modele_ia(description)
    elif genre in ("analyse", "demande"):
        if genre == "demande":
            d = get_object_or_404(DemandeAgent, id=c.get("id"), entreprise=ent)
            table, description = d.table_cible, d.texte
        if table:
            moteur.generer(tache="analysis_script",
                           contexte_donnees=agent._contexte_agent_avec_ontologie(table, ent),
                           demande_utilisateur=description, mode="script",
                           instructions_table=table.prompt_rapport)
    elif genre == "document":
        agent.generer_script_document(get_object_or_404(DocumentGenere, id=c.get("id"), entreprise=ent))
    elif genre == "tache":
        tache = get_object_or_404(TachePlanifiee, id=c.get("id"), entreprise=ent)
        refus = _interdit_non_superuser(request) or _interdit_non_proprietaire_tache(request, tache)
        if refus:
            return refus
        agent.generer_script_tache(tache)


@login_required
@require_POST
def api_contexte_ia(request):
    refus = _interdit_lecteur(request)
    if refus:
        return refus
    jeton = CAPTURE.set(True)
    try:
        reponse = _generer(request, _entreprise_courante(request), json.loads(request.body or "{}"))
    except ContexteCapture as capture:
        return JsonResponse({"contexte": capture.args[0]})
    finally:
        CAPTURE.reset(jeton)
    return reponse or JsonResponse({"erreur": "Aucun contexte disponible."}, status=400)
