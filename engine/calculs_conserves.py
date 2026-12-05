"""Calculs de la page Statistiques (tests d'hypothèse, probabilités) CONSERVÉS : chaque résultat obtenu est enregistré tel quel
(`CalculStatistique`) et devient une carte du catalogue des synthèses. Rien n'est recalculé ensuite."""
import hashlib
import json
import logging

logger = logging.getLogger(__name__)

TECHNIQUES = ("vides",)      # paramètres de la requête qui ne décrivent pas le calcul


def conserver(request, table, genre, resultat, lecture_seule):
    """Enregistre le résultat et pose `resultat["conserve"]` (True / False ; absent pour un lecteur ou une table en lecture seule, qui
    n'ont pas de synthèses). Un même calcul relancé avec le même résultat n'ajoute pas de seconde carte. Ne lève jamais : la page affiche
    toujours le résultat, et signale s'il n'a pas pu être conservé."""
    if lecture_seule:
        return resultat
    try:
        from .models import CalculStatistique, MembreEntreprise
        from .statistiques import nettoyer
        from .views_geo import _Encodeur
        from .vue_groupe import table_generale
        membre = MembreEntreprise.objects.filter(utilisateur=request.user, entreprise=table.entreprise).first()
        if membre is None or membre.role not in ("admin", "agent"):
            return resultat
        saisie = {k: v for k, v in request.GET.items() if v not in (None, "") and k not in TECHNIQUES}
        donnees = json.loads(json.dumps(nettoyer(resultat), cls=_Encodeur))
        empreinte = hashlib.sha256(json.dumps([genre, saisie, donnees], sort_keys=True).encode("utf-8")).hexdigest()
        CalculStatistique.objects.get_or_create(table=table_generale(table), empreinte=empreinte,
                                                defaults={"entreprise": table.entreprise, "auteur": membre, "genre": genre, "saisie": saisie, "resultat": donnees})
        resultat["conserve"] = True
    except Exception:
        logger.exception("calcul statistique non conservé (table=%s)", getattr(table, "id", None))
        resultat["conserve"] = False
    return resultat
