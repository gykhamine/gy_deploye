"""Déclenchement CONDITIONNEL des tâches (voir models.TachePlanifiee,
mode_declenchement="condition").

Complète le premier volet des tâches (répétitives, planifiées sur une heure
ou un intervalle) par un second volet : une tâche peut être lancée
automatiquement quand un événement réel se produit sur les données de
l'entreprise, plutôt qu'à une date fixe. Sept catégories (voir
TachePlanifiee.CONDITION_CATEGORIE_CHOICES) :

  - "enregistrement"    : un nouvel enregistrement est créé (n'importe quelle table)
  - "client"             : un nouvel enregistrement est créé dans une table client
                            (TableDynamique.est_table_membres=True)
  - "recherche"           : une recherche est exécutée (engine.views.api_lignes)
  - "relation"            : une nouvelle relation/liaison est créée dans l'ontologie
                            (ChampDynamique.type_champ="relation") — condition_parametres
                            peut préciser {"champ_id":…} pour restreindre à UN type de
                            relation, et {"sous_type":"surveillee"|"interdite"} pour de
                            la documentation/priorité côté utilisateur (la mécanique de
                            déclenchement est la même, seul le libellé change).
  - "densite_relation"    : le NOMBRE de relations (mêmes filtres que ci-dessus) franchit
                            le seuil condition_parametres["seuil"] — état mémorisé dans
                            condition_derniere_alerte pour ne pas redéclencher en boucle.
  - "kpi"                 : un IndicateurKPI (condition_parametres["kpi_id"]) entre en
                            alerte/danger OU atteint son objectif — appelé depuis
                            kpi._notifier_si_entree_en_alerte, qui dédoublonne déjà (via
                            IndicateurKPI.dernier_etat_alerte / objectif_notifie).
                            condition_parametres["evenement"] choisit lequel : "alerte"
                            (défaut, et seul comportement des tâches créées avant l'ajout
                            de ce paramètre), "objectif" ou "les_deux". Le script reçoit
                            aussi contexte["evenement"] ("alerte" / "objectif") pour savoir
                            ce qui l'a déclenché.
  - "blockchain"          : un nouveau Bloc est ajouté à la chaîne de l'entreprise —
                            condition_parametres["type_evenement"] filtre optionnellement
                            sur le type de transaction (voir models.Bloc).

Chaque déclenchement respecte un délai de repos anti-rafale (voir
_respecte_cooldown) réutilisant intervalle_type/intervalle_valeur, PUIS lance
la tâche via Celery : génération IA + exécution au tout premier déclenchement
(script_genere vide), simple exécution du script déjà généré ensuite — exactement
le même script est donc réutilisé à chaque nouvel événement, comme pour une
tâche planifiée répétitive.
"""
from engine.i18n import t
import logging

from django.utils import timezone

logger = logging.getLogger(__name__)

_DELTA_SECONDES = {"secondes": 1, "minutes": 60, "heures": 3600, "jours": 86400}


def _respecte_cooldown(tache):
    """En mode conditionnel, intervalle_type/intervalle_valeur = délai de repos
    minimum entre deux déclenchements (0 ou "unique" = aucun repos, toujours
    autorisé)."""
    if tache.intervalle_type == "unique" or not tache.intervalle_valeur:
        return True
    if not tache.derniere_execution:
        return True
    facteur = _DELTA_SECONDES.get(tache.intervalle_type)
    if not facteur:
        return True
    ecoule = (timezone.now() - tache.derniere_execution).total_seconds()
    return ecoule >= facteur * tache.intervalle_valeur


def _lancer(tache, contexte_execution=None):
    """Lance la tâche : génère le script au tout premier déclenchement
    (aucun script encore prêt), sinon réexécute directement le script déjà
    généré — même logique que les boutons ▶ Exécuter / 🔁 Régénérer côté UI.

    `contexte_execution` (dict JSON-sérialisable, optionnel) est transmis tel
    quel jusqu'à `agent.executer_tache`, qui le passe à `executer(contexte)`
    dans le script généré — c'est ce qui permet au script de retrouver la
    donnée PRÉCISE (enregistrement_id...) qui a déclenché CETTE exécution,
    en plus de la table (condition_table) à laquelle la tâche reste liée.

    Le passage à "en_cours" est un UPDATE atomique unique (exclude + update),
    pas un save() après lecture (voir bug corrigé 2026-09-24) : deux
    événements quasi simultanés sur le même déclencheur lisaient chacun
    l'ancien statut avant que l'autre n'ait sauvegardé, et lançaient la
    tâche deux fois. Ici, seul l'appel dont l'UPDATE affecte réellement une
    ligne (donc qui a "gagné" la course) poursuit."""
    from . import tasks as _taches
    from .models import TachePlanifiee

    maj = TachePlanifiee.objects.filter(id=tache.id).exclude(statut="en_cours").update(statut="en_cours")
    if not maj:
        return False  # deja en cours (ou verrouillee par un evenement concurrent) : on ne double pas
    if tache.script_genere:
        _taches.executer_tache_planifiee_tache.delay(tache.id, contexte_execution)
    else:
        _taches.generer_et_executer_tache_tache.delay(tache.id, contexte_execution)
    return True   # lancee (les appelants existants ignorent la valeur ; la messagerie s'en sert pour ne perdre aucun signal)


def _taches_actives(entreprise_id, categorie, table_id=None):
    from .models import TachePlanifiee

    qs = TachePlanifiee.objects.filter(
        entreprise_id=entreprise_id, actif=True,
        mode_declenchement="condition", condition_categorie=categorie,
    )
    if table_id is not None:
        from django.db.models import Q
        qs = qs.filter(Q(condition_table_id=table_id) | Q(condition_table__isnull=True))
    return list(qs)


def _contexte_execution(categorie, table_id, contexte):
    """Construit le dict transmis au script (voir _lancer / agent.executer_tache) :
    reprend `contexte` (déjà utilisé ci-dessus pour le filtrage par tâche) en
    l'assainissant pour Celery (JSON), et y ajoute `categorie`/`table_id` pour
    que le script sache toujours dans quel cadre il a été appelé, même s'il
    n'utilise pas `enregistrement_id`."""
    c = {k: v for k, v in (contexte or {}).items()}
    if isinstance(c.get("types_evenement"), set):
        c["types_evenement"] = sorted(c["types_evenement"])  # set -> liste (JSON-sérialisable)
    c["categorie"] = categorie
    if table_id is not None:
        c["table_id"] = table_id
    return c


def declencher_depuis_formulaire(table, enregistrement_id):
    """Lance la tâche choisie PAR LE FORMULAIRE de `table` (TableDynamique.tache_declenchee), si elle existe et est active.
    Appelé à chaque nouvel enregistrement (signal apps.declencheur_tache_enregistrement) : formulaire client, formulaire agent, import…
    Même lancement que les tâches conditionnelles (_lancer) ; le script reçoit contexte["enregistrement_id"] et contexte["categorie"] = "formulaire".
    Le délai de repos de la tâche ne s'applique que si elle est elle-même conditionnelle (sinon intervalle = planification)."""
    try:
        tache = table.tache_declenchee
        if tache is None or not tache.actif or tache.entreprise_id != table.entreprise_id:
            return
        if tache.mode_declenchement == "condition" and not _respecte_cooldown(tache):
            return
        _lancer(tache, _contexte_execution("formulaire", table.id, {"enregistrement_id": enregistrement_id}))
    except Exception:
        logger.exception("declencheur formulaire : table %s", getattr(table, "id", None))


def _lancer_choisie(tache, entreprise_id, categorie, table_id, contexte):
    """Lancement d'une tâche CHOISIE sur un objet (formulaire, KPI, alerte SIEM) : même règles que declencher_depuis_formulaire —
    tâche active, de la même entreprise que l'événement, délai de repos seulement si elle est elle-même conditionnelle."""
    if tache is None or not tache.actif:
        return
    if entreprise_id is not None and tache.entreprise_id != entreprise_id:
        return
    if tache.mode_declenchement == "condition" and not _respecte_cooldown(tache):
        return
    _lancer(tache, _contexte_execution(categorie, table_id, contexte))


def declencher_depuis_kpi(kpi, evenement):
    """Lance la tâche choisie sur le KPI : `evenement` = "alerte" (entrée en alerte/danger → kpi.tache_alerte) ou "objectif" (objectif atteint →
    kpi.tache_objectif). Appelé depuis kpi._notifier_si_entree_en_alerte, qui dédoublonne déjà (une seule fois par entrée dans l'état).
    Le script reçoit contexte["kpi_id"], contexte["evenement"] et contexte["categorie"] = "kpi". Ne lève jamais."""
    try:
        tache = kpi.tache_alerte if evenement == "alerte" else kpi.tache_objectif
        _lancer_choisie(tache, kpi.entreprise_id, "kpi", kpi.table_source_id, {"kpi_id": kpi.id, "evenement": evenement})
    except Exception:
        logger.exception("declencheur kpi : kpi %s (%s)", getattr(kpi, "id", None), evenement)


def declencher_depuis_alerte_siem(regle, gravite, message, ip="", entreprise_id=None):
    """Lance la tâche choisie pour l'alerte SIEM `regle` (siem_noyau.config()["actions_alertes"][regle] = id de tâche), si elle existe.
    Appelé par siem_noyau.alerter pour chaque alerte réellement émise (les alertes dédoublonnées ne relancent rien).
    Si l'alerte concerne une entreprise précise, seule une tâche de CETTE entreprise est lancée. Le script reçoit contexte["regle"], ["gravite"],
    ["message"], ["ip"] et contexte["categorie"] = "siem". Ne lève jamais."""
    try:
        from . import siem_noyau
        from .models import TachePlanifiee
        tache_id = (siem_noyau.config().get("actions_alertes") or {}).get(regle)
        if not tache_id:
            return
        tache = TachePlanifiee.objects.filter(id=tache_id).first()
        _lancer_choisie(tache, entreprise_id, "siem", None, {"regle": regle, "gravite": gravite, "message": (message or "")[:400], "ip": ip or ""})
    except Exception:
        logger.exception("declencheur siem : regle %s", regle)


def declencher_depuis_alerte(entreprise_id, source, type_alerte, table_id=None, contexte=None):
    """Lance la tâche choisie (ActionAlerte, voir alertes_actions.py) pour l'alerte `type_alerte` de la page `source`, si elle existe.
    La tâche propre à `table_id` l'emporte sur celle de la source. Même lancement que les autres tâches choisies (_lancer_choisie) : tâche active
    et de la même entreprise, délai de repos seulement si elle est elle-même conditionnelle. Le script reçoit contexte[\"source\"],
    contexte[\"type_alerte\"], contexte[\"categorie\"] = source, contexte[\"table_id\"] et les détails de l'alerte (valeurs simples). Ne lève jamais.
    Renvoie True si une tâche a été demandée."""
    try:
        from . import alertes_actions
        tache = alertes_actions.tache_pour(entreprise_id, source, type_alerte, table_id)
        if tache is None or not tache.actif or tache.entreprise_id != entreprise_id:
            return False
        simple = {}
        for k, v in (contexte or {}).items():
            if isinstance(v, (str, int, float, bool, type(None))):
                simple[str(k)] = v
            else:
                try:   # liste / dict de valeurs simples (ex. les alertes d'une même évaluation) : conservée telle quelle, dans une limite de taille
                    import json as _json
                    simple[str(k)] = v if len(_json.dumps(v, ensure_ascii=False)) <= 20000 else str(v)[:400]
                except (TypeError, ValueError):
                    simple[str(k)] = str(v)[:400]
        simple["source"], simple["type_alerte"] = source, type_alerte
        _lancer_choisie(tache, entreprise_id, source, table_id, simple)
        return True
    except Exception:
        logger.exception("declencheur alerte : %s/%s", source, type_alerte)
        return False


def evaluer_conditions(entreprise_id, categorie, table_id=None, contexte=None):
    """Point d'entrée générique : évalue et déclenche toutes les tâches
    conditionnelles actives de l'entreprise pour `categorie` (et éventuellement
    restreintes à `table_id`). `contexte` est un dict libre propre à chaque
    catégorie (ex: {"champ_id":…} pour "relation", {"kpi_id":…} pour "kpi"),
    utilisé ici pour le filtrage PAR TÂCHE, et transmis ensuite (assaini par
    _contexte_execution) jusqu'au script exécuté — voir _lancer."""
    try:
        taches = _taches_actives(entreprise_id, categorie, table_id)
        if not taches:
            return
        contexte = contexte or {}
        for tache in taches:
            try:
                if categorie == "relation":
                    champ_filtre = tache.condition_parametres.get("champ_id")
                    if champ_filtre and str(champ_filtre) != str(contexte.get("champ_id")):
                        continue
                elif categorie == "kpi":
                    kpi_filtre = tache.condition_parametres.get("kpi_id")
                    if kpi_filtre and str(kpi_filtre) != str(contexte.get("kpi_id")):
                        continue
                    voulu = (tache.condition_parametres or {}).get("evenement") or "alerte"
                    if voulu != "les_deux" and voulu != (contexte.get("evenement") or "alerte"):
                        continue
                elif categorie == "blockchain":
                    type_filtre = tache.condition_parametres.get("type_evenement")
                    types_evenement = contexte.get("types_evenement")
                    if types_evenement is not None:
                        # Plusieurs types regroupés dans UN SEUL bloc (voir Bloc.
                        # ajouter_transactions, import en masse) : un seul passage
                        # par tâche pour tout le bloc (bug corrigé 2026-09-24 — une
                        # tâche sans filtre se relançait sinon une fois par type
                        # distinct présent dans le même bloc).
                        if type_filtre and type_filtre not in types_evenement:
                            continue
                    elif type_filtre and type_filtre != contexte.get("type_evenement"):
                        continue
                if not _respecte_cooldown(tache):
                    continue
                _lancer(tache, _contexte_execution(categorie, table_id, contexte))
            except Exception:
                logger.exception(t("engine/declencheurs.py:g:166:34"), tache.id, categorie)
    except Exception:
        logger.exception(t("engine/declencheurs.py:g:168:26"), entreprise_id, categorie)


def evaluer_densite_relation(entreprise_id, table_id=None, champ_id=None):
    """Catégorie à seuil ("densite_relation") : pull, pas événementielle pure —
    compare le nombre ACTUEL de relations (filtré comme la tâche le demande) au
    seuil configuré, et ne redéclenche que lors d'un FRANCHISSEMENT (mémorisé
    dans condition_derniere_alerte), jamais tant que le compte reste au-dessus."""
    from .models import ValeurChamp

    taches = _taches_actives(entreprise_id, "densite_relation", table_id)
    if not taches:
        return
    for tache in taches:
        try:
            params = tache.condition_parametres or {}
            seuil = params.get("seuil")
            if seuil is None:
                continue
            qs = ValeurChamp.objects.filter(
                champ__type_champ="relation", valeur__gt="",
                champ__table__entreprise_id=entreprise_id,
            )
            # BUG corrigé (2026-09-24) : `champ_id` ici est le champ précis qui vient de
            # déclencher l'évaluation (voir apps.py, appel systématique avec champ_id=champ.id).
            # L'utiliser en repli quand la tâche n'a PAS choisi de champ_id dans ses paramètres
            # réduisait à tort le décompte à ce seul champ à chaque fois — l'option "Toutes les
            # relations (table ci-dessus)" ne comptait donc jamais que le champ qui venait de
            # changer, jamais le total de la table. Seul condition_parametres["champ_id"]
            # (le choix explicite de la tâche) doit restreindre le décompte ; `champ_id`
            # (paramètre de fonction) ne sert plus qu'à sélectionner les tâches actives (table_id).
            cible_champ = params.get("champ_id")
            if cible_champ:
                qs = qs.filter(champ_id=cible_champ)
            elif tache.condition_table_id:
                qs = qs.filter(champ__table_id=tache.condition_table_id)
            total = qs.count()
            etat = "au_dessus" if total >= int(seuil) else "en_dessous"
            if etat == "au_dessus" and tache.condition_derniere_alerte != "au_dessus":
                if _respecte_cooldown(tache):
                    _lancer(tache, _contexte_execution("densite_relation", table_id, {"champ_id": cible_champ, "seuil": seuil, "total": total}))
                tache.condition_derniere_alerte = "au_dessus"
                tache.save(update_fields=["condition_derniere_alerte"])
            elif etat == "en_dessous" and tache.condition_derniere_alerte != "en_dessous":
                tache.condition_derniere_alerte = "en_dessous"
                tache.save(update_fields=["condition_derniere_alerte"])
        except Exception:
            logger.exception(t("engine/declencheurs.py:g:215:30"), tache.id)
