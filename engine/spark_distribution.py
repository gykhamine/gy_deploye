"""Distribution des calculs par Spark : les MÊMES fonctions, déjà écrites, tournent sur tous les serveurs du cluster.

Principe. Tous les serveurs ont le même code et la même configuration : une fonction qui marche sur le serveur hôte marche
à l'identique sur les autres. Spark n'en réécrit aucune et ne traduit aucune requête : il sert à les faire travailler
ENSEMBLE (répartir les tâches, exécuter la même fonction sur les mêmes données, rassembler les résultats à la fin).
La répartition elle-même est dans spark_taches.py ; ce module garde ce qui est commun : configuration relue à chaud,
sessions GYSpark (engine/gyspark.py), serveurs de secours, disjoncteur, statistiques et journal (erreurs comprises) affichés par la page.
"""
import json
import logging
import os
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as DelaiDepasse
from pathlib import Path

from django.conf import settings

from engine.i18n import t

from . import spark_config
from engine.i18n import t as _gt  # noqa: E402

logger = logging.getLogger(__name__)

_verrou = threading.RLock()
_cfg, _cfg_date, _cfg_controle, _cfg_signature = None, None, 0.0, ""
_sessions = {}                      # (adresse, port) -> SparkSession
_morts = {}                         # (adresse, port) -> instant jusqu'auquel on l'ignore
_pool = None
_echecs, _pause_jusqua = 0, 0.0

_stats = {"taches": 0, "reussies": 0, "erreurs_taches": 0, "locales": 0, "repli": 0, "erreurs": 0, "lots": 0,
          "ms_spark": 0.0, "n_spark": 0, "ms_local": 0.0, "n_local": 0, "derniere_erreur": "", "pauses": 0, "declines": 0}
_raisons = Counter()
_journal = deque(maxlen=60)
_dernier_envoi = 0.0
_PERIODE_STATS_S = 5


# ── Configuration relue à chaud ──────────────────────────────────────────────

def _signature(cfg):
    pertinent = {k: cfg[k] for k in ("session", "hote", "secours", "ressources")}
    return json.dumps(pertinent, sort_keys=True)


def config():
    """Configuration courante. Relue si le fichier a changé (contrôle au plus toutes les 2 s : une lecture de métadonnées)."""
    global _cfg, _cfg_date, _cfg_controle, _cfg_signature
    maintenant = time.monotonic()
    if _cfg is not None and maintenant - _cfg_controle < 2:
        return _cfg
    with _verrou:
        _cfg_controle = maintenant
        date = spark_config.date_fichier(settings.BASE_DIR)
        if _cfg is None or date != _cfg_date:
            brute = spark_config.charger(settings.BASE_DIR)
            cfg, erreurs = spark_config.valider(brute)
            if erreurs:   # un fichier abîmé ne doit jamais activer quoi que ce soit
                logger.error(_gt("rg6.msg.105"), " | ".join(erreurs))
                cfg["actif"] = False
            signature = _signature(cfg)
            if _cfg is not None and signature != _cfg_signature:
                _fermer_sessions()
            _cfg, _cfg_date, _cfg_signature = cfg, date, signature
    return _cfg


def _fermer_sessions():
    global _echecs, _pause_jusqua
    for s in list(_sessions.values()):
        try:
            s.stop()
        except Exception:
            pass
    _sessions.clear()
    _morts.clear()
    _echecs, _pause_jusqua = 0, 0.0


# ── Statistiques (un fichier par processus, agrégés par la page) ─────────────

def _noter(cle, n=1):
    with _verrou:
        _stats[cle] += n


def _noter_duree(genre, ms):
    with _verrou:
        _stats["ms_" + genre] += ms
        _stats["n_" + genre] += 1


def _noter_raison(raison):
    with _verrou:
        if raison in _raisons or len(_raisons) < 40:
            _raisons[raison] += 1


def _journaliser(genre, fonction, **infos):
    with _verrou:
        _journal.appendleft({"t": time.time(), "genre": genre, "fonction": " ".join(str(fonction).split())[:300],
                             "initiateur": noeud(), **infos})


def _dossier_stats():
    from .stockage import SYSTEME
    return Path(settings.MEDIA_ROOT) / SYSTEME / "spark_stats"


def _envoyer_stats(force=False):
    global _dernier_envoi
    maintenant = time.monotonic()
    if not force and maintenant - _dernier_envoi < _PERIODE_STATS_S:
        return
    _dernier_envoi = maintenant
    try:
        dossier = _dossier_stats()
        dossier.mkdir(parents=True, exist_ok=True)
        with _verrou:
            corps = {"pid": os.getpid(), "ts": time.time(), "stats": dict(_stats), "raisons": dict(_raisons),
                     "journal": list(_journal)[:25], "pause": max(0.0, _pause_jusqua - time.monotonic())}
        tmp = dossier / f".{os.getpid()}.tmp"
        tmp.write_text(json.dumps(corps, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, dossier / f"{os.getpid()}.json")
    except Exception:  # les statistiques ne doivent jamais gêner une requête
        logger.debug(_gt("rg5.msg.005"), exc_info=True)


def etat_global():
    """Statistiques de TOUS les processus (gunicorn, Celery…) : fichiers récents du dossier spark_stats."""
    total, raisons, journal, pause, vivants = Counter(), Counter(), [], 0.0, 0
    derniere_erreur, limite = "", time.time() - 120
    try:
        fichiers = list(_dossier_stats().glob("*.json"))
    except OSError:
        fichiers = []
    for f in fichiers:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if d["ts"] < limite:
                if d["ts"] < time.time() - 86400:
                    f.unlink(missing_ok=True)
                continue
        except (OSError, ValueError, KeyError):
            continue
        vivants += 1
        for k, v in d["stats"].items():
            if isinstance(v, (int, float)):
                total[k] += v
            elif v and k == "derniere_erreur":
                derniere_erreur = v
        raisons.update(d.get("raisons") or {})
        journal += d.get("journal") or []
        pause = max(pause, d.get("pause") or 0)
    journal.sort(key=lambda e: e["t"], reverse=True)
    sp, ba = total["n_spark"], total["n_local"]
    return {"processus": vivants, "stats": dict(total), "derniere_erreur": derniere_erreur,
            "raisons": dict(raisons.most_common(12)), "journal": journal[:40], "pause_s": round(pause, 1),
            "ms_spark_moyen": round(total["ms_spark"] / sp, 1) if sp else None,
            "ms_local_moyen": round(total["ms_local"] / ba, 1) if ba else None}


# ── GYSpark, sessions, serveurs ──────────────────────────────────────────────

def gyspark_version():
    """(version, None) ou (None, message) : version du moteur GYSpark (engine/gyspark.py, intégré : rien à installer)."""
    try:
        from . import gyspark
        return gyspark.__version__, None
    except Exception as exc:
        return None, str(exc)[:200]


def _candidats(cfg):
    if cfg["session"] == "local":
        return [("local", 0)]
    h = cfg["hote"]
    # L'initiateur devient l'hôte : il parle d'abord au serveur GYSpark de SON nœud (même port partout), puis à l'hôte
    local = [("localhost", h["port_connect"])] if cfg.get("initiateur_local") else []
    liste = [(h["adresse"], h["port_connect"])] if h["adresse"] else []
    return local + liste + [(s["adresse"], s["port_connect"]) for s in cfg["secours"]]


def _noeuds_gyspark(adresse, port):
    """Fournisseur des nœuds GYSpark (relu à chaud) : le serveur de l'entrée, puis ceux de l'hôte, des workers et des secours.
    Quand l'initiateur est l'hôte (`localhost`), son propre serveur est joint par localhost et n'est pas compté deux fois."""
    from . import spark_service

    def _liste():
        cfg = config()
        p = cfg["hote"]["port_connect"]
        moi = spark_service.identifiants_locaux(noeud()) if adresse == "localhost" else set()
        liste = [("127.0.0.1" if adresse == "localhost" else adresse, port)]
        for e in ([cfg["hote"]] if cfg["hote"]["adresse"] else []) + list(cfg["workers"]) + list(cfg["secours"]):
            a = e.get("adresse")
            cible = (a, int(e.get("port_connect") or p)) if a else None
            if cible and str(a).lower() not in moi and cible != (adresse, port) and cible not in liste:
                liste.append(cible)
        return liste
    return _liste


def _creer_session(cfg, adresse, port):
    from .gyspark import SparkSession
    r = cfg["ressources"]
    if cfg["session"] == "local":
        s = (SparkSession.builder.master("local[*]").appName("agentgy")
             .config("spark.driver.memory", f"{r['memoire_driver_go']}g")
             .config("spark.sql.shuffle.partitions", str(r["partitions_calcul"])).getOrCreate())
    else:
        s = SparkSession.builder.remote(f"sc://{adresse}:{port}").getOrCreate()
        s.conf.set("gyspark.secret", cfg.get("secret") or "")
        s.definir_noeuds(_noeuds_gyspark(adresse, port))
    for cle, val in (("spark.sql.session.timeZone", "UTC"),):
        try:
            s.conf.set(cle, val)
        except Exception:
            pass  # réglage statique côté serveur : il garde sa valeur
    return s


def _session(cfg, adresse, port):
    cle = (adresse, port)
    with _verrou:
        s = _sessions.get(cle)
        if s is None:
            s = _sessions[cle] = _creer_session(cfg, adresse, port)
        return s


def _est_mort(cle):
    return _morts.get(cle, 0) > time.monotonic()


def _port_vivant(adresse, port):
    return adresse == "local" or spark_config.sonder_port(adresse, port, timeout=1).get("ok")


def sonder_spark(adresse, port, delai=8):
    """Test d'un serveur depuis la page : port ouvert, puis vraie requête GYSpark (`SELECT 1`) et version."""
    t0 = time.monotonic()
    sonde = spark_config.sonder_port(adresse, port, timeout=3)
    if not sonde["ok"]:
        return sonde
    version, erreur = gyspark_version()
    if erreur:
        return {"ok": False, "ms": sonde["ms"], "erreur": erreur}

    def _essai():
        from .gyspark import SparkSession
        s = SparkSession.builder.remote(f"sc://{adresse}:{port}").create()
        s.conf.set("gyspark.secret", config().get("secret") or "")
        try:
            s.sql("SELECT 1").collect()
            return s.version
        finally:
            try:
                s.stop()
            except Exception:
                pass

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        v = pool.submit(_essai).result(timeout=delai)
        return {"ok": True, "ms": int((time.monotonic() - t0) * 1000), "version": v, "client": version}
    except DelaiDepasse:
        return {"ok": False, "ms": int((time.monotonic() - t0) * 1000), "erreur": t("engine/spark_distribution.py:delai_sonde")}
    except Exception as exc:
        return {"ok": False, "ms": int((time.monotonic() - t0) * 1000), "erreur": str(exc).strip().splitlines()[0][:200]}
    finally:
        pool.shutdown(wait=False)




# ── Partagé avec spark_taches.py ─────────────────────────────────────────────

def noeud():
    """Nom de CE nœud du cluster : c'est l'INITIATEUR des tâches lancées ici."""
    import socket
    return getattr(settings, "CLUSTER_NOEUD", "") or socket.gethostname()


def message_court(exc):
    """Première ligne du message d'une exception, bornée : c'est ce que la page affiche."""
    texte = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    return f"{type(exc).__name__}: {texte}"[:240] if texte else type(exc).__name__


def pause_en_cours():
    return _pause_jusqua > time.monotonic()


def signaler_erreur(exc, **infos):
    """Une erreur (Spark ou fonction distribuée) REMONTE sur la page : dernier message, compteur et ligne du journal."""
    with _verrou:
        _stats["derniere_erreur"] = message_court(exc) if isinstance(exc, BaseException) else str(exc)[:240]
    _journaliser("erreur", infos.pop("fonction", ""), erreur=_stats["derniere_erreur"], **infos)
    _envoyer_stats(force=True)


def _echec(exc):
    """Compte l'échec de Spark ; après N de suite, pause (disjoncteur) : les tâches s'exécutent alors sur ce serveur."""
    global _echecs, _pause_jusqua
    lim = config()["limites"]
    with _verrou:
        _echecs += 1
        _stats["erreurs"] += 1
        if _echecs >= lim["echecs_avant_pause"]:
            _pause_jusqua = time.monotonic() + lim["pause_s"]
            _echecs = 0
            _stats["pauses"] += 1
    signaler_erreur(exc, serveur="spark")


def _succes():
    global _echecs
    _echecs = 0


def session_active(cfg):
    """(session, "adresse:port") du premier serveur qui répond (hôte, puis secours) ; lève la dernière erreur sinon."""
    derniere = None
    for adresse, port in _candidats(cfg):
        cle = (adresse, port)
        if _est_mort(cle):
            continue
        try:
            if adresse != "local" and not _port_vivant(adresse, port):
                raise ConnectionError(f"{adresse}:{port}")        # ce candidat ne tourne pas : on passe au suivant, sans perdre le lot
            return _session(cfg, adresse, port), (noeud() if adresse == "localhost" else f"{adresse}:{port}")
        except Exception as exc:
            derniere = exc
            _morts[cle] = time.monotonic() + 10
            _sessions.pop(cle, None)
    raise derniere or RuntimeError(t("engine/spark_distribution.py:aucun_serveur"))


def oublier_session(serveur):
    """Après une erreur de transport : on ne réutilise pas ce serveur pendant 10 s (le suivant, de secours, prend la main)."""
    adresse, _, port = serveur.rpartition(":")
    cle = (adresse, int(port) if port.isdigit() else 0)
    _morts[cle] = time.monotonic() + 10
    s = _sessions.pop(cle, None)
    try:
        s and s.stop()
    except Exception:
        pass


def interrompre():
    """Délai dépassé : demande à Spark d'abandonner les opérations en cours de ce client."""
    for s in list(_sessions.values()):
        try:
            getattr(s, "interruptAll")()
        except Exception:
            pass
