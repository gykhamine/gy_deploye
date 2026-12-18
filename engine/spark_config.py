"""Configuration de la distribution des calculs par Spark — SANS dépendance Django (même principe que cluster.py).

Un fichier `spark_config.json` (droits 600, écriture atomique) à côté de `cluster_config.json`. Sans ce fichier, ou avec
"actif": false, RIEN ne change : les calculs s'exécutent sur ce serveur, comme avant (spark_taches.py).

Contrairement au cluster (réglages Django lus UNE fois au démarrage), cette configuration est relue à chaud : la date du
fichier est comparée à chaque calcul (une seule lecture de métadonnées). Activer, passer de
« observation » à « actif » ou changer de serveur ne demande donc aucun redémarrage de Django.

Vocabulaire :
  - serveur hôte      : le serveur GYSpark principal que Django interroge d'abord ;
  - serveurs de secours : serveurs GYSpark de redondance, essayés dans l'ordre si l'hôte ne répond plus ;
  - workers           : les machines qui exécutent le calcul (utile pour générer leurs scripts de démarrage ; Django
                        ne leur parle jamais directement).
"""
import copy
import hashlib
import ipaddress
import json
import os
import socket
import tempfile
import time
from pathlib import Path

from engine.i18n import t, tf

NOM_FICHIER = "spark_config.json"

SESSIONS = ("connect", "local")


def defaut():
    return {
        "actif": False,
        "automatique": True,          # Python démarre et surveille le serveur GYSpark sur chaque nœud, sans intervention (spark_service.py)
        "initiateur_local": True,     # le nœud qui reçoit la demande en devient l'hôte : il parle à SON serveur GYSpark (localhost)
        "session": "connect",         # connect : serveurs GYSpark des nœuds ; local : GYSpark dans le processus (essais)
        "hote": {"nom": "", "adresse": "", "port_connect": 15002},
        "secours": [],                # [{"nom": "", "adresse": "", "port_connect": 15002}]
        "workers": [],                # [{"nom": "", "adresse": "", "coeurs": 0, "memoire_go": 0, "cpu_pct": 0}]
        "ressources": {
            "memoire_executeur_go": 2, "coeurs_executeur": 2, "memoire_driver_go": 1,
            "partitions_calcul": 8,      # nombre maximal de morceaux de travail répartis en même temps
        },
        "charge": {"charge_max_pct": 80,   # un nœud déjà chargé au-delà (charge CPU / cœurs, en %) DÉCLINE le lot : l'initiateur le refait
                   "nice": 10,             # priorité système du calcul Spark (0-19) : le serveur web du nœud passe devant
                   "plafond_actif": True},  # True : chaque machine n'offre à Spark que les cœurs de sa ligne (coeurs / cpu_pct) ; False : tous ses cœurs
        "taches": {"lots_min": 2, "tranche_min": 1000},       # en dessous de ce nombre de lots, le calcul reste sur ce serveur
        "limites": {"delai_s": 30, "echecs_avant_pause": 3, "pause_s": 30},
        "installation": {"code_dir": "", "python": "python3", "reglages_django": "gyplatform.settings"},
        "secret": "",                 # secret du cluster GYSpark (signe les messages) — jamais réaffiché
        "version": 0,
        "modifie_le": 0,
    }


def chemin_config(base_dir=None):
    if os.environ.get("GYPLATFORM_SPARK_CONFIG"):
        return Path(os.environ["GYPLATFORM_SPARK_CONFIG"])
    return Path(base_dir or Path(__file__).resolve().parent.parent) / NOM_FICHIER


def _fusion(base, apport):
    for cle, val in (apport or {}).items():
        if isinstance(base.get(cle), dict) and isinstance(val, dict):
            _fusion(base[cle], val)
        else:
            base[cle] = val
    return base


def charger(base_dir=None):
    try:
        with open(chemin_config(base_dir), encoding="utf-8") as f:
            return _fusion(defaut(), json.load(f))
    except (OSError, ValueError):
        return defaut()


def date_fichier(base_dir=None):
    """Date de modification du fichier (0 s'il n'existe pas) : le middleware s'en sert pour relire à chaud."""
    try:
        return os.stat(chemin_config(base_dir)).st_mtime_ns
    except OSError:
        return 0


def sauvegarder(cfg, base_dir=None):
    cfg = copy.deepcopy(cfg)
    cfg["version"] = int(cfg.get("version") or 0) + 1
    cfg["modifie_le"] = time.time()
    cible = chemin_config(base_dir)
    fd, tmp = tempfile.mkstemp(dir=str(cible.parent), prefix=".spark_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, cible)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return cfg


# ── Validation ──────────────────────────────────────────────────────────────

def _hote_ok(h):
    return bool(h) and len(h) <= 253 and all(c.isalnum() or c in ".-_" for c in h)


def _port_ok(p):
    try:
        return 1 <= int(p) <= 65535
    except (TypeError, ValueError):
        return False


def _borne(valeur, mini, maxi, defaut_):
    try:
        return max(mini, min(maxi, int(float(valeur))))
    except (TypeError, ValueError):
        return defaut_


def _liste_texte(v):
    if isinstance(v, str):
        v = v.replace(",", "\n").splitlines()
    return [str(x).strip() for x in (v or []) if str(x).strip()]


def valider(cfg):
    """(configuration normalisée, erreurs lisibles). Une configuration inactive n'exige rien."""
    cfg = _fusion(defaut(), copy.deepcopy(cfg or {}))
    erreurs = []
    cfg["actif"] = bool(cfg["actif"])
    cfg["initiateur_local"] = bool(cfg.get("initiateur_local"))
    cfg["automatique"] = bool(cfg.get("automatique", True))
    if cfg["session"] not in SESSIONS:
        cfg["session"] = "connect"

    h = cfg["hote"]
    h["nom"] = str(h.get("nom") or "").strip()
    h["adresse"] = str(h.get("adresse") or "").strip()
    h.pop("port_master", None), h.pop("port_ui", None)       # ancien Spark (JVM) : plus utilisés
    h["port_connect"] = int(h["port_connect"]) if _port_ok(h.get("port_connect")) else 15002
    cfg["secours"] = [{"nom": str(s.get("nom") or s.get("adresse")).strip(), "adresse": str(s.get("adresse") or "").strip(),
                       "port_connect": int(s["port_connect"]) if _port_ok(s.get("port_connect")) else 15002}
                      for s in cfg.get("secours") or [] if (s or {}).get("adresse")]
    cfg["workers"] = [{"nom": str(w.get("nom") or w.get("adresse")).strip(), "adresse": str(w.get("adresse") or "").strip(),
                       "coeurs": _borne(w.get("coeurs"), 0, 4096, 0), "memoire_go": _borne(w.get("memoire_go"), 0, 65536, 0),
                       "cpu_pct": _borne(w.get("cpu_pct"), 0, 100, 0)}
                      for w in cfg.get("workers") or [] if (w or {}).get("adresse")]

    r = cfg["ressources"]
    r["memoire_executeur_go"] = _borne(r.get("memoire_executeur_go"), 1, 4096, 2)
    r["coeurs_executeur"] = _borne(r.get("coeurs_executeur"), 1, 256, 2)
    r["memoire_driver_go"] = _borne(r.get("memoire_driver_go"), 1, 1024, 1)
    r["partitions_calcul"] = _borne(r.get("partitions_calcul"), 1, 4000, 8)
    cfg["charge"]["charge_max_pct"] = _borne(cfg["charge"].get("charge_max_pct"), 0, 1000, 80)
    cfg["charge"]["nice"] = _borne(cfg["charge"].get("nice"), 0, 19, 10)
    cfg["charge"]["plafond_actif"] = bool(cfg["charge"].get("plafond_actif", True))
    cfg["taches"]["lots_min"] = _borne(cfg["taches"].get("lots_min"), 1, 100000, 2)
    cfg["taches"]["tranche_min"] = _borne(cfg["taches"].get("tranche_min"), 1, 10_000_000, 1000)     # lignes minimum par tranche (entraînement/inférence répartis)
    li = cfg["limites"]
    li["delai_s"] = _borne(li.get("delai_s"), 1, 3600, 30)
    li["echecs_avant_pause"] = _borne(li.get("echecs_avant_pause"), 1, 100, 3)
    li["pause_s"] = _borne(li.get("pause_s"), 1, 3600, 30)
    ins = cfg["installation"]
    for ancien in ("spark_home", "version_spark", "utilisateur"):      # réglages de l'ancien Spark (JVM) : plus utilisés, retirés d'un fichier existant
        ins.pop(ancien, None)
    ins["code_dir"] = str(ins.get("code_dir") or "").strip()
    ins["python"] = str(ins.get("python") or "python3").strip()
    ins["reglages_django"] = str(ins.get("reglages_django") or "gyplatform.settings").strip()
    cfg["secret"] = str(cfg.get("secret") or "")

    for chemin in ins["code_dir"], ins["python"], ins["reglages_django"]:
        if any(c in chemin for c in "\n\r\"'`$;&|<>"):
            erreurs.append(tf("engine/spark_config.py:chemin_invalide", v1=chemin[:60]))
    if not cfg["actif"]:
        return cfg, erreurs

    if cfg["session"] == "connect":
        if not _hote_ok(h["adresse"]):
            erreurs.append(t("engine/spark_config.py:hote_requis"))
        for s in cfg["secours"]:
            if not _hote_ok(s["adresse"]):
                erreurs.append(tf("engine/spark_config.py:secours_invalide", v1=s["nom"]))
    for w in cfg["workers"]:
        if not _hote_ok(w["adresse"]):
            erreurs.append(tf("engine/spark_config.py:worker_invalide", v1=w["nom"]))
    if cfg["workers"] and len(cfg["secret"]) < 16:
        erreurs.append(t("engine/spark_config.py:secret_court"))
    return cfg, erreurs


def fusionner_secrets(nouveau, ancien):
    """La page n'affiche jamais le secret : un champ renvoyé vide conserve l'ancien."""
    nouveau = copy.deepcopy(nouveau)
    if not nouveau.get("secret"):
        nouveau["secret"] = ancien.get("secret", "")
    return nouveau


def masquer(cfg):
    cfg = copy.deepcopy(cfg)
    cfg["secret_defini"] = bool(cfg.get("secret"))
    cfg["secret"] = ""
    return cfg


def empreinte(cfg):
    """SHA-256 de la configuration SANS secret : c'est ce que la blockchain système enregistre."""
    sans = masquer(cfg)
    for cle in ("secret_defini", "version", "modifie_le"):
        sans.pop(cle, None)
    return hashlib.sha256(json.dumps(sans, sort_keys=True).encode()).hexdigest()


def avertissements(cfg):
    """Ce qui ne bloque pas l'enregistrement mais mérite l'attention de l'administrateur."""
    av = []
    if not cfg["actif"]:
        return av
    serveurs = [cfg["hote"]["adresse"], *[s["adresse"] for s in cfg["secours"]]]
    for a in filter(None, serveurs):
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip.is_global:
            av.append(tf("engine/spark_config.py:adresse_publique", v1=a))
    if cfg["session"] == "connect" and (cfg["workers"] or cfg["secours"]) and not cfg["installation"]["code_dir"]:
        av.append(t("engine/spark_config.py:code_dir_absent"))
    if cfg["secours"] and cfg["session"] != "connect":
        av.append(t("engine/spark_config.py:secours_ignores"))
    return av


# ── Sonde ───────────────────────────────────────────────────────────────────

def sonder_port(adresse, port, timeout=3):
    """{ok, ms, erreur} : le port répond-il ? (la poignée de main GYSpark est testée par spark_distribution)"""
    t0 = time.monotonic()
    try:
        with socket.create_connection((adresse, int(port)), timeout=timeout):
            return {"ok": True, "ms": int((time.monotonic() - t0) * 1000)}
    except OSError as exc:
        return {"ok": False, "ms": int((time.monotonic() - t0) * 1000), "erreur": str(exc)[:160]}


# ── Scripts de mise en place (affichés par la page, copiés par l'administrateur) ─

def generer_scripts(cfg):
    """{nom_du_fichier: contenu}. Rien n'est exécuté ici : l'administrateur copie ces fichiers sur les serveurs (secours manuel :
    en mode automatique, le superviseur lance déjà le serveur GYSpark de chaque nœud)."""
    h, ins = cfg["hote"], cfg["installation"]
    sortie = {}
    sortie["demarrer-gyspark.sh"] = "\n".join([
        "#!/bin/sh", "# " + t("engine/spark_config.py:script_gyspark"), "set -e",
        f"export DJANGO_SETTINGS_MODULE={ins['reglages_django']}", f"export PYTHONPATH={ins['code_dir'] or '<dossier_du_code>'}",
        "export GYSPARK_SECRET=__REMPLACER_PAR_LE_SECRET__   # " + t("engine/spark_config.py:script_secret"),
        f"nice -n {cfg['charge']['nice']} {ins['python']} -m engine.gyspark serve --port {h['port_connect']}", ""])
    sortie["pare-feu.txt"] = "\n".join([
        "# " + t("engine/spark_config.py:script_pare_feu"),
        f"firewall-cmd --permanent --add-rich-rule='rule family=ipv4 source address=<IP_NOEUD> port port={h['port_connect']} protocol=tcp accept'",
        "firewall-cmd --reload", ""])
    return sortie
