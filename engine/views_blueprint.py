"""Page « Blueprint » : configurer visuellement, en une validation, tout ce que l'éditeur sait partager entre tables :
colonnes (GroupePartage), lignes (GroupePartageLigne) et cellules (GroupePartageCellule).
La synchronisation reste celle de l'existant (apps.propager_groupe_partage) ; ici on ne fait qu'écrire les groupes,
avec les mêmes fonctions que l'éditeur (partage_donnees)."""
import json

from django.contrib.auth.decorators import login_required
from django.db import router, transaction
from django.db.models import Count, Q, TextField
from django.db.models.functions import Cast
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from . import tables_systeme
from .i18n import t, tf
from .models import (Bloc, CellulePartagee, ChampDynamique, ConteneurTables, CouleurNoeudOntologie, Enregistrement, LignePartagee,
                     MembreEntreprise)
from .partage_donnees import TYPES_NON_PARTAGEABLES, relier_cellules, relier_lignes, retirer_cellule, retirer_ligne
from .views import (_entreprise_courante, _erreur_constantes, _erreur_partage_entre_tables, _erreur_partage_vers_constante,
                    _erreur_structure_groupe, _label_enregistrement, _lignes_accessibles,
                    _interdit_lecteur, _resoudre_groupe_partage, _vue_autorisee)
from .views_modules import _tables_pour_modules

TEXTES = ("centre", "proposer", "valider", "annuler", "retirer", "aide", "confirmer", "ok", "rien", "aucun", "choisir", "err_type", "relation", "noms", "noms_exact", "noms_proche", "noms_mot",
          "stats", "st_tables", "st_colonnes", "st_liens", "st_partages", "st_relations", "st_liees", "st_moyenne", "st_densite",
          "st_ensembles", "st_table_max", "st_colonne_max", "st_isolees", "st_classement", "st_table", "st_tables_liees", "st_nb_liens",
          "couleur", "couleur_lien", "st_correspondance", "st_par_colonne", "st_colonne", "st_type_lien", "st_lien_partage",
          "st_lien_relation", "st_colonne_liee", "st_liee_a", "st_nb_colonnes_liees",
          "mode", "mode_colonnes", "mode_lignes", "mode_cellules", "aide_lignes", "aide_cellules", "recherche", "precedent", "suivant",
          "sans_ligne", "lie")

PAGE = 10   # lignes affichées par table en mode lignes / cellules (recherche et pages : le serveur ne renvoie jamais toute la table)


class Refus(ValueError):
    pass


def _txt(cle):
    return t(f"engine/blueprint:{cle}")


def _contexte(request):
    entreprise = _entreprise_courante(request)
    membre = MembreEntreprise.objects.filter(utilisateur=request.user, entreprise=entreprise).first()
    if _interdit_lecteur(request) or not _vue_autorisee(membre, "blueprint"):
        return entreprise, None, None
    return entreprise, [x for x in _tables_pour_modules(entreprise, membre) if not tables_systeme.refus_ecriture(x)], membre


@login_required
@ensure_csrf_cookie
def vue_blueprint(request):
    if _contexte(request)[1] is None:
        return redirect("engine:profile")
    return render(request, "engine/blueprint.html", {"conteneurs": ConteneurTables.objects.filter(entreprise=_entreprise_courante(request)),
                                                    "textes": {c: _txt(c) for c in TEXTES}})


def _du_conteneur(entreprise, tables, identifiant):
    """Segmentation : seules les tables du conteneur choisi (un groupe de tables y compte pour une seule : sa première partie)."""
    conteneur = ConteneurTables.objects.filter(entreprise=entreprise, id=int(identifiant)).first()
    if conteneur is None:
        raise Refus(_txt("err_acces"))
    ids = set(conteneur.tables.values_list("id", flat=True))
    for groupe in conteneur.groupes.all():
        premiere = groupe.tables.order_by("id").first()
        if premiere:
            ids.add(premiere.id)
    return [x for x in tables if x.id in ids]


def _enregistrer_positions(conteneur_id, tables, recu):
    """Fusionne les positions reçues (tables du conteneur seulement) : celles des tables non visibles sont conservées."""
    permises = {str(x.id) for x in tables}
    with transaction.atomic(using=router.db_for_write(ConteneurTables)):
        conteneur = ConteneurTables.objects.select_for_update().get(id=conteneur_id)
        positions = dict(conteneur.disposition_blueprint or {})
        for cle, (x, y) in recu.items():
            if cle in permises:
                positions[cle] = [round(max(-100000.0, min(100000.0, float(v)))) for v in (x, y)]
        conteneur.disposition_blueprint = positions
        conteneur.save(update_fields=["disposition_blueprint"])


def _creer_relation(entreprise, tables, table_id, champ_id, agent_id):
    """Nouvelle colonne « relation » dans la table de départ (et toutes les parties de son groupe) vers la table de la colonne visée.
    Aucune colonne existante n'est modifiée ; facultative, pour ne pas invalider les lignes déjà saisies."""
    table = next((x for x in tables if x.id == table_id), None)
    cible = ChampDynamique.objects.filter(id=champ_id, table__in=tables).select_related("table").first()
    if table is None or cible is None:
        raise Refus(_txt("err_acces"))
    parties = [table] + (list(table.groupe.tables.exclude(id=table.id)) if table.groupe_id else [])
    erreur = _erreur_structure_groupe(parties)
    if erreur:
        raise Refus(erreur)
    if table.champs.filter(type_champ="relation", relation_vers=cible.table, relation_champ_affichage=cible.slug).exists():
        return
    pris = set(ChampDynamique.objects.filter(table__in=parties).values_list("slug", flat=True))
    base, n = cible.table.nom, 1
    nom = base
    while nom.lower().replace(" ", "_") in pris:
        n += 1
        nom = f"{base} {n}"
    for partie in parties:
        plafond = partie.plafond_colonnes
        if plafond is not None and partie.champs.count() >= plafond:
            raise Refus(tf("engine/views/_part_002.py:g:126:24", v1=plafond))
        ChampDynamique.objects.create(table=partie, nom=nom, slug=nom.lower().replace(" ", "_"), type_champ="relation",
                                      obligatoire=False, relation_vers=cible.table, relation_champ_affichage=cible.slug,
                                      ordre=partie.champs.count())
        partie.provient_fichier = False
        partie.save(update_fields=["provient_fichier"])
    Bloc.ajouter_transaction(entreprise.id, {"type": "restructuration_table", "table_id": table.id, "table": table.nom,
                                             "agent_id": agent_id, "nouveaux_champs": [nom.lower().replace(" ", "_")],
                                             "tables_du_groupe_impactees": [x.id for x in parties[1:]]})


def _appliquer(entreprise, tables, liens, retraits):
    """Mêmes règles que le partage depuis la structure d'une table : mêmes fonctions de contrôle et de fusion des groupes."""
    champs = {c.id: c for c in ChampDynamique.objects.filter(table__in=tables).select_related("table")}
    if any(i not in champs for i in retraits + [i for lien in liens for i in lien]):
        raise Refus(_txt("err_acces"))
    ChampDynamique.objects.filter(id__in=retraits).update(groupe_partage=None)
    touchees = {}
    for a, b in liens:
        source = ChampDynamique.objects.select_related("table").get(id=a)   # relu : un lien précédent a pu changer son groupe
        cible = champs[b]
        groupes = [g for g in (source.groupe_partage_id, ChampDynamique.objects.get(id=b).groupe_partage_id) if g]
        types = set(ChampDynamique.objects.filter(groupe_partage_id__in=groupes).values_list("type_champ", flat=True))
        if len(types | {source.type_champ, cible.type_champ}) > 1:   # même type de données pour tout le partage
            raise Refus(_txt("err_type"))
        donnees = {"nom": source.nom, "type": source.type_champ, "groupe_partage_id": source.groupe_partage_id,
                   "partage_cibles": [{"table_id": cible.table_id, "slug": cible.slug}]}
        erreur = _erreur_constantes([donnees]) or _erreur_partage_vers_constante([donnees])
        if erreur:
            raise Refus(erreur)
        source.groupe_partage = _resoudre_groupe_partage(entreprise, donnees)
        source.save(update_fields=["groupe_partage"])
        for table in (source.table, cible.table):
            if table.groupe_id:
                touchees[table.groupe_id] = table.groupe
    for groupe in touchees.values():
        erreur = _erreur_partage_entre_tables(list(groupe.tables.values_list("id", flat=True)))
        if erreur:
            raise Refus(erreur)   # la transaction annule tout


def _ligne(utilisateur, membre, tables, ligne_id):
    """Ligne d'une table du conteneur (ou d'une partie de son groupe), si ce membre y a droit : mêmes règles que l'éditeur."""
    e = Enregistrement.objects.select_related("table").filter(id=ligne_id).first()
    carte = e and next((x for x in tables if x.id == e.table_id or (x.groupe_id and x.groupe_id == e.table.groupe_id)), None)
    if carte is None or not _lignes_accessibles(utilisateur, membre, carte).filter(id=e.id).exists():
        raise Refus(_txt("err_acces"))
    return e


def _cellule(utilisateur, membre, tables, ligne_id, champ_id):
    e = _ligne(utilisateur, membre, tables, ligne_id)
    champ = e.table.champs.filter(id=champ_id).first()
    if champ is None:
        raise Refus(_txt("err_acces"))
    return e, champ


def _groupes(modele, **filtre):
    """{clé du membre: (groupe, nombre d'autres membres)} : de quoi tracer les liens existants et signaler ceux hors de la page."""
    membres = list(modele.objects.filter(**filtre))
    tailles = dict(modele.objects.filter(groupe_id__in={m.groupe_id for m in membres}).values_list("groupe_id").order_by().annotate(n=Count("id")))
    return {m: (m.groupe_id, tailles[m.groupe_id] - 1) for m in membres}


def _page_lignes(utilisateur, membre, table, q, debut):
    qs = _lignes_accessibles(utilisateur, membre, table)
    if q:   # valeurs en colonnes ou, pour une table NoSQL, texte du JSON
        qs = qs.annotate(texte_json=Cast("valeurs_json", TextField())).filter(Q(valeurs__valeur__icontains=q) | Q(texte_json__icontains=q)).distinct()
    total = qs.count()
    page = list(qs.select_related("table").prefetch_related("valeurs__champ").order_by("id")[debut:debut + PAGE])
    liens = {m.enregistrement_id: v for m, v in _groupes(LignePartagee, enregistrement__in=page).items()}
    return {"total": total, "page": PAGE, "lignes": [{"id": e.id, "label": _label_enregistrement(e), "groupe": liens.get(e.id, (None, 0))[0],
                                        "lies": liens.get(e.id, (None, 0))[1]} for e in page]}


def _cellules_de(ligne):
    """Cellules partageables d'une ligne, avec leur valeur (tronquée) et leur groupe de partage."""
    valeurs = ligne.to_dict()
    liens = {m.champ_id: v for m, v in _groupes(CellulePartagee, enregistrement=ligne).items()}
    return [{"champ": c.id, "nom": c.nom, "valeur": "" if valeurs.get(c.slug) is None else str(valeurs[c.slug])[:60],
             "groupe": liens.get(c.id, (None, 0))[0], "lies": liens.get(c.id, (None, 0))[1]}
            for c in ligne.table.champs.all() if c.type_champ not in TYPES_NON_PARTAGEABLES]


def _appliquer_donnees(utilisateur, membre, entreprise, tables, corps):
    """Partages de lignes et de cellules : retraits d'abord, puis liens ; tout ou rien (transaction de l'appelant)."""
    lignes, cellules = corps.get("lignes") or {}, corps.get("cellules") or {}
    for i in lignes.get("retraits", []):
        retirer_ligne(_ligne(utilisateur, membre, tables, int(i)))
    for l, c in cellules.get("retraits", []):
        retirer_cellule(*_cellule(utilisateur, membre, tables, int(l), int(c)))
    for a, b in lignes.get("liens", []):
        if int(a) != int(b):
            relier_lignes(entreprise, [_ligne(utilisateur, membre, tables, int(i)) for i in (a, b)])
    for a, b in cellules.get("liens", []):
        if [int(x) for x in a] != [int(x) for x in b]:
            erreur = relier_cellules(entreprise, [_cellule(utilisateur, membre, tables, int(l), int(c)) for l, c in (a, b)])
            if erreur:
                raise Refus(erreur)


@login_required
@require_http_methods(["GET", "POST"])
def api_blueprint(request):
    entreprise, tables, membre = _contexte(request)
    if tables is None:
        return JsonResponse({"erreur": _txt("err_acces")}, status=403)
    try:
        tables = _du_conteneur(entreprise, tables, request.GET.get("conteneur", ""))
    except ValueError:
        return JsonResponse({"erreur": _txt("choisir")}, status=400)
    try:
        if request.GET.get("lignes"):   # une page de lignes d'une table du conteneur
            carte = next((x for x in tables if x.id == int(request.GET["lignes"])), None)
            if carte is None:
                raise Refus(_txt("err_acces"))
            return JsonResponse(_page_lignes(request.user, membre, carte, request.GET.get("q", "").strip(), max(0, int(request.GET.get("debut", 0)))))
        if request.GET.get("cellules"):   # les cellules d'une ligne
            return JsonResponse({"cellules": _cellules_de(_ligne(request.user, membre, tables, int(request.GET["cellules"])))})
    except Refus as e:
        return JsonResponse({"erreur": str(e)}, status=400)
    except (ValueError, TypeError):
        return JsonResponse({"erreur": _txt("err_acces")}, status=400)
    if request.method == "POST":
        try:
            corps = json.loads(request.body or "{}")
            if "positions" in corps:
                _enregistrer_positions(int(request.GET["conteneur"]), tables, corps["positions"])
                return JsonResponse({"ok": True})
            liens = [(int(a), int(b)) for a, b in corps.get("liens", [])]
            retraits = [int(i) for i in corps.get("retraits", [])]
            relations = [(int(a), int(b)) for a, b in corps.get("relations", [])]
            with transaction.atomic(using=router.db_for_write(ChampDynamique)):
                _appliquer(entreprise, tables, liens, retraits)
                for table_id, champ_id in relations:
                    _creer_relation(entreprise, tables, table_id, champ_id, request.user.id)
                _appliquer_donnees(request.user, membre, entreprise, tables, corps)
        except Refus as e:
            return JsonResponse({"erreur": str(e)}, status=400)
        except (ValueError, TypeError, AttributeError):
            return JsonResponse({"erreur": _txt("err_acces")}, status=400)
    positions = ConteneurTables.objects.values_list("disposition_blueprint", flat=True).get(id=int(request.GET["conteneur"]))
    # Couleurs : même stockage que les nœuds de l'ontologie (« table:<id> ») ; les liaisons sont rangées sous « lien:<champ>-<champ> ».
    couleurs = {n: c for n, c in CouleurNoeudOntologie.objects.filter(entreprise=entreprise).values_list("noeud", "couleur")
                if n.startswith(("table:", "lien:"))}
    return JsonResponse({"couleurs": couleurs, "positions": positions or {}, "tables": [{"id": x.id, "nom": x.nom, "champs": [
        {"id": c.id, "nom": c.nom, "slug": c.slug, "type": c.type_champ, "groupe": c.groupe_partage_id,
         "partageable": c.type_champ != "constante",
         "vers": c.relation_vers_id if c.type_champ == "relation" else None, "affiche": c.relation_champ_affichage} for c in x.champs.all()]} for x in tables]})
