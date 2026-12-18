"""Exécution distribuée des fonctions EXISTANTES : Spark répartit le travail, il ne réécrit rien.

Tous les serveurs du cluster ont le même code et la même configuration : une fonction qui marche ici marche à
l'identique sur les autres. `executer(nom, lots)` envoie la même fonction, avec un lot de données par tâche, aux
serveurs Spark, qui l'exécutent chacun sur leurs lots ; les résultats sont rassemblés à la fin, dans l'ordre des lots.

  - Seules les fonctions ENREGISTRÉES (liste blanche : `FONCTIONS` ou `@distribuable`) sont appelables à distance :
    un nom venu d'ailleurs ne peut jamais exécuter autre chose.
  - Les données voyagent en JSON (dates et Decimal conservés) ; un lot non transportable est refusé AVANT l'envoi.
  - Même fonction, mêmes données : le résultat est celui qu'on aurait ici. Si Spark est inactif, en pause, tombé ou
    trop lent, les lots s'exécutent sur CE serveur avec la même fonction : le résultat est identique, seule la durée change.
  - Les erreurs REMONTENT au serveur et s'affichent sur la page Spark : erreur de la fonction (avec le serveur qui l'a
    rencontrée et sa trace), erreur de Spark (serveur injoignable, code absent d'un worker, délai).

Ce module n'importe pas Django au chargement : les workers l'importent pour exécuter la fonction.
"""
import datetime
from engine.i18n import t as _i18n_t, tf as _i18n_tf, td as _i18n_td  # noqa: F401
from engine.i18n import t as _gt, tf as _gtf, tfr as _gtfr, tl as _gtl  # noqa: E402,F401  # i18n-p7
import decimal
import functools
import importlib
import json
import os
import socket
import time
from contextlib import contextmanager
from contextvars import ContextVar
import traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError as DelaiDepasse
from engine.i18n import t as _gt  # noqa: E402

# Nom public -> « module:fonction ». Ajouter une entrée (ou décorer avec @distribuable) suffit à rendre une fonction
# distribuable : elle doit exister, à l'identique, sur tous les serveurs.
FONCTIONS = {
    "statistiques.decrire": "engine.statistiques_donnees:_decrire",
    "statistiques.travail": "engine.statistiques_donnees:_travail",   # le lot ne porte que des références : le worker lit sa colonne dans le Parquet
    "essai.somme": "engine.spark_taches:essai_somme",
    "statistiques.moments": "engine.spark_moments:moments",             # moments d'une TRANCHE de lignes (décomposable : fusion exacte dans spark_moments.fusionner)
    "statistiques.bilan": "engine.spark_quantiles:bilan",                 # quartiles/médianes/percentiles exacts en passes : n, min, max d'UNE plage de lignes
    "statistiques.histogrammes": "engine.spark_quantiles:histogrammes",   # … effectifs et bornes réelles par classe, sur une plage, pour tous les intervalles à la fois
    "statistiques.valeurs_dans": "engine.spark_quantiles:valeurs_dans",   # … valeurs triées d'une plage dans des intervalles (dernière passe)
    "reseau.gradient": "engine.reseau_distribue:gradient_tranche",       # entraînement réparti : gradient d'UNE tranche de lignes (état et lot lus dans le dossier d'échange)
    "reseau.predire": "engine.reseau_distribue:predire_tranche",         # inférence répartie : prédiction d'UNE plage de lignes
    "ia.foret": "engine.spark_forets:arbres",                             # forêt aléatoire répartie : N arbres d'UNE tranche (déclaré ici : un worker ne passe jamais par l'entraînement)
    "ia.inferer": "engine.spark_inference:tranche",                    # inférence répartie d'un lot de lignes : prédiction d'UNE plage
    "siem.correlations": "engine.siem_corr.adaptateur:surveiller_correlations",   # étape « correlations » du cycle SIEM : le worker calcule ET écrit les alertes
}
# Tunnel transparent (engine/spark_tunnel.py) : UNE fonction, un nom public par analyse (le journal de la page Spark montre ainsi laquelle a
# voyagé). Les noms sont ici, pas dans spark_tunnel : un worker ne résout que cette liste blanche, avant d'importer quoi que ce soit d'autre.
ANALYSES_LECTURE = (
    "api_stat_descriptives", "api_stat_test", "api_stat_probabilites", "api_series_analyse",
    "api_geo_analyse", "api_anova_analyse", "api_factorielle_analyse",
)
# Routes dont la vue ÉCRIT en base (KPI : valeur, historique, alertes). Le worker qui les exécute a le droit d'écrire dans la base commune ;
# les fichiers Parquet, eux, ne sont jamais écrits par un worker.
ECRITURES_TUNNEL = ("api_kpis", "api_kpi_detail", "api_recalculer_kpi")
ANALYSES_TUNNEL = ANALYSES_LECTURE + ECRITURES_TUNNEL
FONCTIONS.update({f"tunnel.{nom}": "engine.spark_tunnel:requete" for nom in ANALYSES_TUNNEL})
FONCTIONS_ECRIVANTES = frozenset({f"tunnel.{nom}" for nom in ECRITURES_TUNNEL} | {"siem.correlations"})   # seules fonctions dont un worker peut écrire en base
# Analyses dont la vue répartit ELLE-MÊME ses lignes (fonctions `@par_lignes`) : sur une grosse table elles restent sur l'initiateur, qui répartit les tranches ;
# un worker ne relance jamais Spark (voir `executer`). Petite table : elles voyagent entières comme les autres.
ANALYSES_REPARTIES = ("api_stat_descriptives",)
# Modules qui déclarent des fonctions avec @distribuable / @par_lignes : un worker les importe pour résoudre un nom qu'il ne connaît pas encore.
MODULES_DECORES = ("engine.spark_descriptives",)
PREFIXE_AUTORISE = "engine."          # une fonction hors du code de l'application n'est jamais appelée
TAILLE_MAX_LOT = 8_000_000            # octets de JSON par lot
TRACE_MAX = 1500


class LotTropGros(ValueError):
    """Le lot porte des DONNÉES au lieu de références : tous les nœuds ont la même base et les mêmes fichiers, le lot doit ne porter que des
    identifiants. Ce n'est pas une panne de Spark : le calcul reste ici, sans compter d'échec (le disjoncteur ne se déclenche pas)."""


def distribuable(nom, chemin=None):
    """Décorateur : `@distribuable("rapport.calculer")` enregistre la fonction sous ce nom."""
    def _marquer(fn):
        FONCTIONS[nom] = chemin or f"{fn.__module__}:{fn.__name__}"
        return fn
    return _marquer


def plages(total):
    """Tranches de lignes d'une colonne de `total` lignes : au plus `partitions_calcul` morceaux, aucun sous `tranche_min` lignes (réglages Spark)."""
    try:
        from . import spark_distribution as sd
        cfg = sd.config()
        taille = max(cfg["taches"]["tranche_min"], -(-total // cfg["ressources"]["partitions_calcul"]))
    except Exception:
        taille = total
    taille = max(1, taille)
    return [(a, min(a + taille, total)) for a in range(0, total, taille)] or [(0, 0)]


def par_lignes(nom, fusion=list):
    """Décorateur : la fonction décorée calcule UNE tranche de lignes, `f(source, debut, fin, **kw)` ; elle devient `F(source, total, **kw)`, qui la répartit
    par tranches (chaque nœud lit SA tranche dans le fichier commun : aucune donnée ne voyage) et rend `fusion(résultats des tranches, dans l'ordre)`.
    Avec ou sans Spark, c'est la MÊME fonction sur les MÊMES tranches : Spark inactif, en pause, tombé ou trop peu de tranches (`lots_min`) → elles s'exécutent
    ici, l'une après l'autre. Une tranche en erreur lève : l'appelant garde son calcul habituel. La fonction de tranche reste appelable sous `F.tranche`."""
    def _marquer(fn):
        cible = f"_tranche_{fn.__name__}"          # le nom du module pointe sur `F` ; un worker doit retrouver la fonction de tranche, pas `F`
        setattr(importlib.import_module(fn.__module__), cible, fn)
        distribuable(nom, f"{fn.__module__}:{cible}")(fn)

        @functools.wraps(fn)
        def repartie(source, total, **kw):
            sorties = executer(nom, [{"args": [source, a, b], "kwargs": kw} for a, b in plages(total)])
            for s in sorties:
                if not s["ok"]:
                    raise RuntimeError(s["erreur"])
            return fusion([s["valeur"] for s in sorties])
        repartie.tranche = fn
        return repartie
    return _marquer


def essai_somme(valeurs, echouer=False):
    """Fonction d'essai de la page Spark : somme, et le serveur qui l'a calculée. `echouer` déclenche une erreur exprès."""
    if echouer:
        raise RuntimeError(_gt("rg5.msg.026"))
    return {"somme": sum(valeurs), "noeud": socket.gethostname(), "pid": os.getpid()}


# ── Transport JSON (dates et Decimal conservés) ──────────────────────────────

def _en_json(o):
    if type(o).__name__ in ("_TexteDonnee", "TexteDonnee") and hasattr(o, "_cle"):
        return {"__td__": o._cle}       # texte d'affichage qui sert de donnée : on garde la CLÉ, il se traduit chez l'appelant
    if isinstance(o, datetime.datetime):
        return {"__dt__": o.isoformat()}
    if isinstance(o, datetime.date):
        return {"__d__": o.isoformat()}
    if isinstance(o, decimal.Decimal):
        return {"__dec__": str(o)}
    if hasattr(o, "tolist"):          # numpy : scalaire ou tableau
        return o.tolist()
    if isinstance(o, (set, frozenset)):
        return sorted(o, key=str)
    raise TypeError(_i18n_tf("rg2.spark_taches.1", v1=type(o).__name__))


def _de_json(d):
    if len(d) == 1:
        if "__dt__" in d:
            return datetime.datetime.fromisoformat(d["__dt__"])
        if "__d__" in d:
            return datetime.date.fromisoformat(d["__d__"])
        if "__dec__" in d:
            return decimal.Decimal(d["__dec__"])
        if "__td__" in d:
            from engine.i18n import td
            return td(d["__td__"])
    return d


def encoder(valeur):
    return json.dumps(valeur, default=_en_json, ensure_ascii=False)


def decoder(texte):
    return json.loads(texte, object_hook=_de_json)


# ── Appel d'une fonction : IDENTIQUE sur le worker et sur ce serveur ─────────

_prepare = False
MARQUE_OCCUPE = "OCCUPE"          # un nœud trop sollicité décline le lot : l'initiateur le refait
_ECRITURES = ("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "TRUNCATE", "REPLACE", "GRANT", "REVOKE")


_ECRITURE_PERMISE = ContextVar("spark_ecriture_permise", default=False)


@contextmanager
def ecriture_permise(oui=True):
    """Dans ce bloc, la garde du worker laisse passer les écritures (fonctions de FONCTIONS_ECRIVANTES seulement : un seul nœud exécute la tâche)."""
    jeton = _ECRITURE_PERMISE.set(bool(oui))
    try:
        yield
    finally:
        _ECRITURE_PERMISE.reset(jeton)


def _garde_lecture(execute, sql, params, many, context):
    """Crochet posé sur un worker : il CALCULE et n'écrit pas — sauf pour une fonction de FONCTIONS_ECRIVANTES (`ecriture_permise`). Un seul nœud
    exécute une tâche donnée, donc la base commune ne voit jamais deux nœuds écrire pour la même tâche."""
    if _ECRITURE_PERMISE.get():
        return execute(sql, params, many, context)
    if many or sql.lstrip()[:8].upper().startswith(_ECRITURES):
        from engine.i18n import t
        raise PermissionError(t("engine/spark_taches.py:ecriture_refusee"))
    return execute(sql, params, many, context)


def _poser_garde():
    try:
        from django.db import connections
        for alias in connections:
            connections[alias].execute_wrappers.append(_garde_lecture)
    except Exception:
        pass


def charge_pct():
    """Charge actuelle de CE nœud : charge système sur 1 min rapportée au nombre de cœurs, en %."""
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1) * 100
    except (OSError, AttributeError):
        return 0.0


def _preparer(reglages):
    """Sur un worker : charge Django avec les mêmes réglages que l'hôte (même code, même configuration)."""
    global _prepare
    if _prepare or not reglages:
        return
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", reglages)
    try:
        import django
        django.setup()
    except Exception:
        pass            # une fonction pure n'en a pas besoin ; sinon son erreur est renvoyée telle quelle
    _poser_garde()
    _prepare = True


def _charger_decores():
    for module in MODULES_DECORES:
        try:
            importlib.import_module(module)
        except Exception:
            pass


def _resoudre(nom):
    chemin = FONCTIONS.get(nom)
    if not chemin:
        _charger_decores()          # un worker n'a pas encore importé le module qui déclare ce nom (décorateur)
        chemin = FONCTIONS.get(nom)
    if not chemin:
        raise LookupError(_gtf("engine/spark_taches.py:241:27", v1=(nom)))
    module, _, fonction = chemin.partition(":")
    if not module.startswith(PREFIXE_AUTORISE):
        raise LookupError(_i18n_tf("rg2.spark_taches.2", v1=nom))
    return getattr(importlib.import_module(module), fonction)


def appeler(charge):
    """charge = texte JSON {nom, args, kwargs, reglages} -> dict {ok, valeur|erreur, trace, noeud, ms}. Ne lève jamais."""
    t0 = time.monotonic()
    nom = "?"
    try:
        c = decoder(charge)
        nom = c["nom"]
        _preparer(c.get("reglages"))
        maxi = c.get("charge_max_pct") or 0
        if maxi and charge_pct() > maxi:       # ce nœud sert d'abord SES clients : il décline, l'initiateur refait le lot
            raise RuntimeError(f"{MARQUE_OCCUPE}: {socket.gethostname()} {charge_pct():.0f} % > {maxi} %")
        if c.get("langue"):
            from engine.i18n import utiliser_langue
            utiliser_langue(c["langue"])
        with ecriture_permise(nom in FONCTIONS_ECRIVANTES):
            valeur = _resoudre(nom)(*c.get("args", []), **c.get("kwargs", {}))
        return {"ok": True, "valeur": encoder(valeur), "erreur": "", "trace": "", "noeud": socket.gethostname(),
                "ms": (time.monotonic() - t0) * 1000}
    except BaseException as exc:      # y compris ImportError d'un worker dont le code manque : il doit REMONTER
        return {"ok": False, "valeur": "", "erreur": _court(exc, nom), "trace": traceback.format_exc()[-TRACE_MAX:],
                "noeud": socket.gethostname(), "ms": (time.monotonic() - t0) * 1000}


def _court(exc, nom=""):
    texte = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    return (f"{nom} : " if nom and nom != "?" else "") + (f"{type(exc).__name__}: {texte}" if texte else type(exc).__name__)[:240]


SCHEMA_ENTREE = "i long, charge string"
SCHEMA_SORTIE = _gtfr("engine/spark_taches.py:277:17")


def executer_pandas(lots):
    """Fonction exécutée SUR LES WORKERS par `mapInPandas` : chaque ligne = un lot, une ligne de résultat par lot."""
    import pandas as pd
    for pdf in lots:
        sortie = [dict(i=int(i), **appeler(charge)) for i, charge in zip(pdf["i"], pdf["charge"])]
        yield pd.DataFrame(sortie, columns=["i", "ok", "valeur", "erreur", "trace", "noeud", "ms"])


# ── Côté serveur Django ──────────────────────────────────────────────────────

def _pool():
    global _POOL
    if _POOL is None:
        _POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="spark-taches")
    return _POOL


_POOL = None


def _charges(nom, lots, reglages, charge_max=0, initiateur=""):
    from engine.i18n import langue_courante
    langue, sorties = langue_courante(), []     # le worker écrit ses messages dans la langue de l'utilisateur
    for lot in lots:
        texte = encoder({"nom": nom, "args": lot.get("args", []), "kwargs": lot.get("kwargs", {}), "reglages": reglages, "langue": langue,
                         "charge_max_pct": charge_max, "initiateur": initiateur})
        if len(texte) > TAILLE_MAX_LOT:
            raise LotTropGros(_i18n_t("rg2.spark_taches.3"))
        sorties.append(texte)
    return sorties


def _sur_spark(cfg, charges, delai_s):
    from . import spark_distribution as sd
    session, serveur = sd.session_active(cfg)
    n_part = max(1, min(len(charges), cfg["ressources"]["partitions_calcul"]))

    def _faire():
        df = session.createDataFrame([(i, c) for i, c in enumerate(charges)], SCHEMA_ENTREE).repartition(n_part)
        return df.mapInPandas(executer_pandas, SCHEMA_SORTIE).collect()

    futur = _pool().submit(_faire)
    try:
        lignes = futur.result(timeout=delai_s)
    except DelaiDepasse:
        futur.cancel()
        sd.interrompre()
        raise TimeoutError(_i18n_tf("rg2.spark_taches.4", v1=delai_s))
    except Exception:
        sd.oublier_session(serveur)
        raise
    par_i = {int(r["i"]): r for r in lignes}
    if len(par_i) != len(charges):
        raise RuntimeError(_i18n_tf("rg2.spark_taches.5", v1=len(par_i), v2=len(charges)))
    return [{k: par_i[i][k] for k in ("ok", "valeur", "erreur", "trace", "noeud", "ms")} for i in range(len(charges))], serveur


def _indice(exc):
    """Message de Spark complété d'un conseil quand la cause est connue (code absent d'un worker)."""
    texte = str(exc)
    if "ModuleNotFoundError" in texte or "No module named" in texte:
        return _i18n_tf("rg2.spark_taches.6", v1=exc)
    if "PYTHON_VERSION_MISMATCH" in texte or "Python in worker has different version" in texte:
        return _i18n_tf("rg2.spark_taches.7", v1=exc)
    return exc


def _appel_direct(nom, lot):
    """Exécution sur CE serveur, sans passer par JSON : exactement l'appel direct d'avant (valeur brute)."""
    t0 = time.monotonic()
    try:
        valeur = _resoudre(nom)(*lot.get("args", []), **lot.get("kwargs", {}))
        return {"ok": True, "valeur": valeur, "erreur": "", "trace": "", "noeud": socket.gethostname(),
                "ms": (time.monotonic() - t0) * 1000}
    except Exception as exc:
        return {"ok": False, "valeur": None, "erreur": _court(exc, nom), "trace": traceback.format_exc()[-TRACE_MAX:],
                "noeud": socket.gethostname(), "ms": (time.monotonic() - t0) * 1000}


def executer(nom, lots, delai_s=None, forcer=False):
    """Exécute `nom` sur chaque lot ({"args": [...], "kwargs": {...}}) et rend, DANS L'ORDRE des lots, une liste de
    {ok, valeur, erreur, trace, noeud, ms, ou}. `valeur` est la vraie valeur Python si ok.
    Ne lève que pour un nom inconnu ; les erreurs de la fonction sont dans le résultat de leur lot et déjà
    signalées sur la page Spark. `forcer` : n'applique pas le seuil `lots_min` (un seul lot part quand même — c'est le cas du tunnel,
    où UNE analyse entière est le lot)."""
    from . import spark_distribution as sd
    if nom not in FONCTIONS:
        raise LookupError(_gtf("engine/spark_taches.py:367:27", v1=(nom)))
    lots = list(lots)
    if not lots:
        return []
    cfg = sd.config()
    resultats, ou = None, "local"
    if cfg["actif"] and not _prepare and not sd.pause_en_cours() and (forcer or len(lots) >= cfg["taches"]["lots_min"]):      # `_prepare` : sur un worker, jamais de Spark en cascade
        t0 = time.monotonic()
        try:
            charges = _charges(nom, lots, os.environ.get("DJANGO_SETTINGS_MODULE", ""), cfg["charge"]["charge_max_pct"], sd.noeud())
            brut, ou = _sur_spark(cfg, charges, delai_s or cfg["limites"]["delai_s"])
            resultats = [{**r, "valeur": decoder(r["valeur"]) if r["ok"] else None} for r in brut]
            for i, r in enumerate(resultats):      # lot décliné par un nœud occupé : l'INITIATEUR le refait, rien ne se perd
                if not r["ok"] and MARQUE_OCCUPE + ":" in r["erreur"]:
                    sd._noter("declines")
                    sd._journaliser("decline", nom, serveur=r["noeud"], erreur=r["erreur"].split(MARQUE_OCCUPE + ": ", 1)[-1])
                    resultats[i] = {**_appel_direct(nom, lots[i]), "decline_par": r["noeud"]}
            sd._succes()
            sd._noter("lots")
            sd._noter_duree("spark", (time.monotonic() - t0) * 1000)
            sd._journaliser("spark", nom, lots=len(lots), ms=round((time.monotonic() - t0) * 1000), serveur=ou)
        except LotTropGros as exc:      # pas une panne : on le signale, sans toucher au disjoncteur qui sert aussi les autres analyses
            sd.signaler_erreur(exc, fonction=nom)
            sd._noter("repli")
            resultats, ou = None, "local"
        except Exception as exc:        # Spark en panne ou lot non transportable : on ne bloque jamais l'utilisateur
            sd._echec(RuntimeError(str(_indice(exc))))
            sd._noter("repli")
            resultats, ou = None, "local"
    if resultats is None:
        t0 = time.monotonic()
        resultats = [_appel_direct(nom, lot) for lot in lots]
        sd._noter("locales", len(lots))
        sd._noter_duree("local", (time.monotonic() - t0) * 1000)
        if cfg["actif"]:        # distribution active mais calcul gardé ici : on le montre (inactive : aucun bruit)
            sd._journaliser("local", nom, lots=len(lots), ms=round((time.monotonic() - t0) * 1000), serveur=socket.gethostname())
    for r in resultats:
        r["ou"] = "local" if r.get("decline_par") else ou
        sd._noter("taches")
        if r["ok"]:
            sd._noter("reussies")
        else:
            sd._noter("erreurs_taches")
            sd.signaler_erreur(r["erreur"], fonction=nom, serveur=r["noeud"], trace=r["trace"])
    sd._envoyer_stats(force=True)
    return resultats


def executer_ou_lever(nom, lots, delai_s=None):
    """Comme `executer`, mais rend directement les valeurs et RELÈVE la première erreur de fonction : même comportement
    qu'un appel direct — l'appelant garde son traitement d'erreur habituel."""
    sorties = executer(nom, lots, delai_s)
    for s in sorties:
        if not s["ok"]:
            raise RuntimeError(s["erreur"])
    return [s["valeur"] for s in sorties]


def repartir(nom, total, taille, fusion, **kw):
    """Découpe 0..total en plages de `taille` lignes, une tâche par plage (chaque nœud lit SA tranche dans le fichier commun : aucune donnée ne voyage),
    puis `fusion` agrège les résultats partiels dans l'ordre. Une plage en erreur lève : l'appelant garde son calcul habituel."""
    lots = [{"args": [a, min(a + taille, total)], "kwargs": kw} for a in range(0, total, taille)]
    sorties = executer(nom, lots)
    for s in sorties:
        if not s["ok"]:
            raise RuntimeError(s["erreur"])
    return fusion([s["valeur"] for s in sorties])
