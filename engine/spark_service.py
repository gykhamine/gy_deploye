"""Démarrage et surveillance AUTOMATIQUES du serveur GYSpark de ce nœud, par Python, en arrière-plan : personne n'installe ni ne lance rien.

Chaque nœud Django (X, Y, Z, W…) exécute ce superviseur avec le serveur. Pour peu que le calcul distribué soit actif (page /spark/), il lance et
surveille SON serveur GYSpark (`python -m engine.gyspark serve`, même port partout). Pas de maître, pas de bail, pas de Java : le client
(engine/gyspark.py) répartit le travail entre les serveurs joignables ; un serveur tombé est relancé après 15 s et, d'ici là, ses tâches passent aux autres
nœuds ou retombent sur le nœud initiateur (même fonction, même résultat, plus lent).

Plafond de CPU PAR MACHINE : chaque nœud lit SA ligne de la liste des workers et en déduit le nombre de cœurs offerts au calcul (`cpu_pct` de ses propres
cœurs, et/ou `coeurs`) ; avec la priorité système `nice`, le serveur web passe devant.

Ce module n'importe pas Django : le lanceur de processus et l'horloge sont injectés (voir tests_spark_service.py).
"""
import atexit
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from engine import spark_config
from engine.i18n import t as _gt  # noqa: E402

RELANCE_S = 15         # pause avant de relancer un processus tombé (pas de tempête de redémarrages)
ARRET_S = 8            # délai laissé à un processus pour s'arrêter avant d'être tué
PAS_S = 5              # période de la boucle


# ── Qui suis-je ? ────────────────────────────────────────────────────────────

def identifiants_locaux(nom_noeud=""):
    """Noms et adresses sous lesquels ce nœud peut figurer dans la configuration."""
    ids = {"localhost", "127.0.0.1"}
    try:
        h = socket.gethostname()
        ids.add(h.lower())
        ids.update(socket.gethostbyname_ex(h)[2])
    except OSError:
        pass
    if nom_noeud:
        ids.add(str(nom_noeud).lower())
    return ids


def _est_moi(entree, ids):
    return str(entree.get("nom") or "").lower() in ids or str(entree.get("adresse") or "").lower() in ids


def coeurs_worker(entree, coeurs_machine, plafond=True):
    """Cœurs offerts au calcul par CETTE machine : le plafond de SA ligne (`coeurs` et/ou `cpu_pct` de ses cœurs) ; tous
    ses cœurs si le plafond est désactivé (interrupteur de la page Spark)."""
    machine = max(1, int(coeurs_machine or 1))
    n = machine
    if not plafond:
        return n
    if entree.get("coeurs"):
        n = min(n, int(entree["coeurs"]))
    if entree.get("cpu_pct"):
        n = min(n, max(1, int(machine * int(entree["cpu_pct"]) / 100)))
    return max(1, n)


# ── Commande (au premier plan : le superviseur la possède et la surveille) ───

def commande_gyspark(cfg, coeurs):
    """Serveur GYSpark de ce nœud (engine/gyspark.py). Le secret passe par l'environnement (GYSPARK_SECRET), jamais par la ligne de commande."""
    return [sys.executable, "-m", "engine.gyspark", "serve", "--host", "0.0.0.0", "--port", str(cfg["hote"]["port_connect"]), "--cores", str(coeurs)]


def _lancer_reel(cmd, env, nice, journal):
    Path(journal).parent.mkdir(parents=True, exist_ok=True)
    sortie = open(journal, "ab")
    try:
        return subprocess.Popen(cmd, env=env, stdout=sortie, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=True, preexec_fn=(lambda: os.nice(nice)) if nice and hasattr(os, "nice") else None)
    finally:
        sortie.close()


def _port_ouvert_reel(adresse, port):
    return spark_config.sonder_port(adresse, port, timeout=1).get("ok", False)


# ── Le superviseur ───────────────────────────────────────────────────────────

class Superviseur:
    def __init__(self, base_dir, nom_noeud="", lancer=None, horloge=time.monotonic, ids=None,
                 coeurs_machine=None, port_ouvert=None):
        self.base_dir = Path(base_dir)
        self.lancer = lancer or _lancer_reel
        self.horloge = horloge
        self.ids = ids if ids is not None else identifiants_locaux(nom_noeud)
        self.coeurs_machine = coeurs_machine or os.cpu_count() or 1
        self.port_ouvert = port_ouvert or _port_ouvert_reel
        self.enfants = {}        # rôle -> (clé de commande, processus)
        self.prochain = {}       # rôle -> heure avant laquelle on ne relance pas

    def _arreter(self, role):
        ent = self.enfants.pop(role, None)
        if not ent:
            return
        proc = ent[1]
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=ARRET_S)
                except Exception:
                    proc.kill()
        except Exception:
            pass

    def tout_arreter(self):
        for role in list(self.enfants):
            self._arreter(role)

    def _assurer(self, role, cmd, env, nice, externe=False):
        """Lance (ou relance) le processus du rôle ; relance si sa commande a changé (nouveau port, nouveau nombre de cœurs)."""
        cle = tuple(cmd)
        ent = self.enfants.get(role)
        if ent and ent[0] != cle:
            self._arreter(role)
            ent = None
        if ent and ent[1].poll() is not None:
            self.enfants.pop(role, None)
            self.prochain[role] = self.horloge() + RELANCE_S
            ent = None
        if ent or externe or self.horloge() < self.prochain.get(role, 0):
            return
        try:
            proc = self.lancer(cmd, env, nice, str(self.base_dir / "logs" / f"gyspark_{role}.log"))
            self.enfants[role] = (cle, proc)
        except Exception:
            self.prochain[role] = self.horloge() + RELANCE_S

    def pas(self):
        """Un tour : rend {'roles': [...]} (utile aux tests et au diagnostic). Inactif, manuel ou session locale : rien ne tourne."""
        cfg = spark_config.charger(self.base_dir)
        if not cfg["actif"] or not cfg.get("automatique", True) or cfg["session"] != "connect":
            self.tout_arreter()
            return {"roles": []}
        ins, h = cfg["installation"], cfg["hote"]
        ligne = next((w for w in cfg["workers"] if _est_moi(w, self.ids)), None)
        coeurs = coeurs_worker(ligne, self.coeurs_machine, cfg["charge"]["plafond_actif"]) if ligne else max(1, self.coeurs_machine // 2)
        env = dict(os.environ)
        env.update({"DJANGO_SETTINGS_MODULE": ins["reglages_django"], "PYTHONPATH": ins["code_dir"] or str(self.base_dir),
                    "GYSPARK_COEURS": str(coeurs)})
        if cfg.get("secret"):
            env["GYSPARK_SECRET"] = cfg["secret"]
        externe = self.port_ouvert("127.0.0.1", h["port_connect"]) and "gyspark" not in self.enfants      # déjà lancé à la main : on le laisse
        self._assurer("gyspark", commande_gyspark(cfg, coeurs), env, cfg["charge"]["nice"], externe)
        return {"roles": ["gyspark"]}

    def boucle(self, arret):
        while not arret.is_set():
            try:
                self.pas()
            except Exception:
                import logging
                logging.getLogger("engine.spark").exception(_gt("rg5.msg.036"))
            arret.wait(PAS_S)
        self.tout_arreter()


# ── Démarrage avec le serveur ────────────────────────────────────────────────

_verrou = threading.Lock()
_fil = None
_arret = threading.Event()


def assurer_service(base_dir, cache=None, nom_noeud=""):
    """Lance (une seule fois par processus, et un seul processus par nœud : verrou de fichier) la boucle du superviseur.
    `cache` n'est plus utilisé (plus de maître à élire) : il reste dans la signature pour les appelants existants."""
    global _fil
    with _verrou:
        if _fil is not None and _fil.is_alive():
            return False
        sup = Superviseur(base_dir, nom_noeud)

        def _tenir_verrou():
            try:
                import fcntl
            except ImportError:           # pas de verrou de fichier (hors POSIX) : pas de supervision automatique
                return
            chemin = Path(base_dir) / "logs" / "gyspark_service.lock"
            chemin.parent.mkdir(parents=True, exist_ok=True)
            f = open(chemin, "a+")
            while not _arret.is_set():
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    _arret.wait(30)        # un autre processus de ce nœud supervise ; on reprend s'il disparaît
            else:
                return
            atexit.register(sup.tout_arreter)
            sup.boucle(_arret)

        _fil = threading.Thread(target=_tenir_verrou, name="gyspark-service", daemon=True)
        _fil.start()
        return True
