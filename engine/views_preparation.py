"""PRÉPARER LES DONNÉES : page + API pour ranger les colonnes d'une table par type et les transformer en nombres.

  GET  /tables/<id>/preparer/                    la page
  GET  /api/tables/<id>/preparer/                colonnes rangées par type, méthode proposée par défaut et méthodes possibles
  POST /api/tables/<id>/preparer/encoder/        {"colonnes": [{"champ_id": 1, "algo": "one_hot"}, ...]}
        Crée de NOUVELLES colonnes numériques (la colonne d'origine n'est jamais modifiée). Chaque colonne source = une entrée du
        journal des transformations : le bouton « Annuler » de la page (ou Ctrl+Z de la table) retire les colonnes créées.

Droits, écriture des cellules, plafond de colonnes et journal : ceux de views_transformation.py (api_deriver_colonne).
"""
import json

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from . import preparation_donnees as prep
from . import views_transformation as _tv
from .i18n import t, tf
from .models import Bloc, ValeurChamp
from .views import _champs_masques_pour
from .views_geo import _acces

TEXTES = (
    "titre", "intro", "retour", "g_nombres", "g_categories", "g_textes", "g_dates", "g_autres", "nombres_note", "autres_note",
    "a_one_hot", "a_ordinal", "a_frequence", "a_tfidf", "a_longueur", "a_nombre", "a_composantes", "propose", "distinctes",
    "exemples", "appliquer", "annuler", "rien", "en_cours", "ok", "annule", "aucune", "erreur", "notes",
)
SUFFIXES = ("ordinal", "frequence", "mots", "jours", "annee", "mois", "jour_semaine")


def _txt(cle, **kw):
    return tf(f"engine/preparer:{cle}", **kw) if kw else t(f"engine/preparer:{cle}")


def _erreur(cle, statut=400, **kw):
    return JsonResponse({"erreur": _txt(cle, **kw)}, status=statut)


@login_required
@ensure_csrf_cookie
def vue_preparer(request, table_id):
    table, lecture_seule, _entreprise, refus = _acces(request, table_id, vue="donnees")
    if refus:
        return refus
    if lecture_seule:
        return redirect(f"/tables/{table.slug}/?retour=1")
    return render(request, "engine/preparer.html", {"table": table, "textes": {c: _txt(c) for c in TEXTES}})


@login_required
@require_http_methods(["GET"])
def api_preparer_apercu(request, table_id):
    table, membre, _entreprise, refus = _tv._membre_table(request, table_id)
    if refus:
        return refus
    if table.groupe_id:
        return _erreur("err_groupe")
    masques = _champs_masques_pour(membre, table)
    colonnes = []
    for champ in table.champs.order_by("ordre"):
        if champ.slug in masques:
            continue
        distincts, exemples = 0, []
        if champ.type_champ in _tv.TYPES_EXCLUS or champ.type_champ not in (prep.NOMBRES + prep.CATEGORIES + prep.TEXTES + prep.DATES):
            groupe = "autres"
        elif champ.type_champ in prep.NOMBRES:
            groupe = "nombres"
        else:
            cellules = _tv._cellules(table, champ, request, membre, groupe=False)
            valeurs = [str(v).strip() for _i, v in cellules if v is not None and str(v).strip() != ""]
            uniques = sorted(set(valeurs))
            distincts, exemples = len(uniques), [u[:40] for u in uniques[:3]]
            groupe = prep.groupe_de(champ.type_champ, distincts, len(valeurs))
        colonnes.append({
            "id": champ.id, "nom": champ.nom, "type": champ.type_champ, "groupe": groupe, "distincts": distincts, "exemples": exemples,
            "defaut": prep.defaut(groupe, distincts), "algos": list(prep.algos_du_groupe(groupe, champ.type_champ)),
        })
    return JsonResponse({"colonnes": colonnes})


@login_required
@require_http_methods(["POST"])
def api_preparer_encoder(request, table_id):
    corps = _tv._corps(request)
    demandes = corps.get("colonnes") if corps else None
    if not isinstance(demandes, list) or not demandes:
        return _erreur("err_requete")
    table, _membre, entreprise, refus = _tv._membre_table(request, table_id)
    if refus:
        return refus
    if table.groupe_id:
        return _erreur("err_groupe")
    suffixes = {c: _txt(f"suf_{c}") for c in SUFFIXES}
    plan, notes, total = [], [], 0
    for d in demandes[:100]:
        try:
            champ_id = int(d.get("champ_id"))
        except (TypeError, ValueError, AttributeError):
            return _erreur("err_requete")
        _t, champ, membre, _e, refus = _tv._contexte(request, table_id, champ_id)
        if refus:
            return refus
        algo = str(d.get("algo") or "")
        if algo not in prep.algos_permis(champ.type_champ):
            return _erreur("err_algo", v1=champ.nom)
        cellules = _tv._cellules(table, champ, request, membre, groupe=False)
        if len(cellules) > _tv.MAX_CELLULES:
            return _erreur("err_lignes", v1=champ.nom)
        try:
            colonnes, note = prep.encoder(algo, champ.nom, champ.type_champ, cellules, suffixes)
        except ValueError:
            return _erreur("err_vide", v1=champ.nom)
        if note:
            notes.append(_txt(note[0], **note[1]))
        total += len(colonnes)
        plan.append((champ, algo, colonnes))
    plafond = table.plafond_colonnes
    if plafond is not None and table.champs.count() + total > plafond:
        return _erreur("err_plafond", v1=total, v2=plafond)
    ajoutees = []
    with transaction.atomic():
        _tv._vider_refaire(table)
        for champ, algo, colonnes in plan:
            creees = []
            for nom_col, type_sortie, valeurs in colonnes:
                nc = _tv._nouvelle_colonne(table, nom_col, type_sortie, "")
                if table.est_nosql:
                    _tv._ecrire(table, nc, [(c, None, v) for c, v in valeurs])
                else:
                    ValeurChamp.objects.bulk_create([ValeurChamp(enregistrement_id=c, champ=nc, valeur=v) for c, v in valeurs], batch_size=1000)
                creees.append((nc, valeurs))
                ajoutees.append(nc.nom)
            _tv._journaliser_colonnes(request, entreprise, table, champ, "encoder", {}, creees,
                                      f"{_txt('titre')} « {champ.nom} » → {', '.join(c.nom for c, _v in creees)}")
            Bloc.ajouter_transaction(entreprise.id, {
                "type": "derivation_colonne", "table_id": table.id, "table": table.nom, "champ": champ.nom, "agent_id": request.user.id,
                "mode": "encoder", "motif": algo, "nouvelles_colonnes": [c.nom for c, _v in creees], "nb_lignes": len(creees[0][1]) if creees else 0})
    _tv._recalculer_dependances(table)
    return JsonResponse({"ajoutees": ajoutees, "nb_journaux": len(plan), "notes": notes})
