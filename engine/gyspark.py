"""GYSpark — le moteur de calcul distribué d'Agentgy : ni Java, ni dépendance externe, un seul module.

Il offre EXACTEMENT la petite surface de session / DataFrame que l'application utilise (voir spark_distribution.py et spark_taches.py) :

    SparkSession.builder.remote("sc://hote:port") / .master("local[*]") / .appName() / .config() / .getOrCreate() / .create()
    session.createDataFrame(lignes, "i long, charge string").repartition(n).mapInPandas(fonction, schema).collect()
    session.sql("SELECT 1"), session.version, session.conf.set(), session.stop(), session.interruptAll()

Fonctionnement. Chaque nœud lance un petit SERVEUR GYSpark (`python -m engine.gyspark serve`, démarré tout seul par le
superviseur spark_service.py) : un port TCP, des messages JSON signés (HMAC avec le secret du cluster) et un lot de processus
Python pour le calcul. Le client (la session) répartit les partitions d'un DataFrame entre les nœuds joignables, en parallèle ;
si un nœud tombe, la partition passe au suivant ; si plus personne ne répond, il lève une erreur de transport et l'appelant
(spark_taches.executer) refait le calcul sur place, comme avec Spark.

Sécurité : un serveur n'exécute que des fonctions de liste blanche (`autoriser`), jamais du code reçu. Avec un secret
(GYSPARK_SECRET côté serveur, `gyspark.secret` côté session) chaque message est signé et vérifié ; sans secret, n'ouvrir le port
qu'à Django. Ce module n'importe pas Django ; pandas n'est chargé que pour exécuter une fonction `mapInPandas`.
"""
import hashlib
from engine.i18n import t as _i18n_t, tf as _i18n_tf, td as _i18n_td  # noqa: F401
import hmac
import importlib
import json
import os
import re
import socket
import socketserver
import struct
import threading
import time
import traceback
import uuid
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from engine.i18n import t as _gt  # noqa: E402
from engine.i18n import tf as _gtf  # noqa: E402

VERSION = "1.0.0"
__version__ = VERSION

PORT_DEFAUT = 15002
TAILLE_MAX = 256 * 1024 * 1024         # octets par message
FONCTIONS_AUTORISEES = {"engine.spark_taches:executer_pandas"}   # seules fonctions qu'un serveur accepte d'exécuter
MORT_S = 10                            # un nœud en erreur de transport est ignoré pendant ce délai


def autoriser(reference):
    """Ajoute une fonction `module:nom` à la liste blanche des serveurs (elle doit exister à l'identique sur tous les nœuds)."""
    FONCTIONS_AUTORISEES.add(reference)


class GYSparkErreur(RuntimeError):
    """Erreur de la fonction ou du serveur (pas du transport) : inutile de réessayer ailleurs."""


class Row(dict):
    """Ligne de résultat : `r["i"]` comme `r.i`."""
    def __getattr__(self, nom):
        try:
            return self[nom]
        except KeyError as exc:
            raise AttributeError(nom) from exc


# ── Messages : 8 octets de taille, 32 octets de signature, JSON ──────────────

def _lire(sock, n):
    morceaux = []
    while n:
        b = sock.recv(min(n, 1 << 20))
        if not b:
            raise EOFError(_i18n_t("rg2.gyspark.1"))
        morceaux.append(b)
        n -= len(b)
    return b"".join(morceaux)


def _signer(secret, corps):
    return hmac.new(secret.encode(), corps, hashlib.sha256).digest() if secret else b"\0" * 32


def _envoyer(sock, objet, secret):
    corps = json.dumps(objet, ensure_ascii=False).encode("utf-8")
    sock.sendall(struct.pack(">Q", len(corps)) + _signer(secret, corps) + corps)


def _recevoir(sock, secret_attendu):
    entete = _lire(sock, 40)
    n = struct.unpack(">Q", entete[:8])[0]
    if n > TAILLE_MAX:
        raise ValueError(_gt("rg5.msg.034"))
    corps = _lire(sock, n)
    if secret_attendu and not hmac.compare_digest(entete[8:], _signer(secret_attendu, corps)):
        raise PermissionError(_gt("rg5.msg.035"))
    return json.loads(corps.decode("utf-8"))


# ── Exécution d'une fonction mapInPandas (dans un processus du lot) ──────────

def _enfant(reference, colonnes, lignes):
    """Importe la fonction `module:nom`, l'applique à UN DataFrame pandas (les lignes) et rend les lignes de sortie."""
    import pandas as pd
    module, _, nom = reference.partition(":")
    fonction = getattr(importlib.import_module(module), nom)
    entree = pd.DataFrame([list(l) for l in lignes], columns=colonnes)
    sorties = [df for df in fonction(iter([entree]))]
    if not sorties:
        return []
    return json.loads(pd.concat(sorties, ignore_index=True).to_json(orient="records", force_ascii=False))


def _reference(fonction):
    return f"{getattr(fonction, '__module__', '')}:{getattr(fonction, '__qualname__', '')}"


# ── Serveur ──────────────────────────────────────────────────────────────────

def _charge(coeurs):
    """Charge de CE nœud (%, moyenne système sur 1 min rapportée aux cœurs) : sert à répartir selon la puissance libre."""
    try:
        return os.getloadavg()[0] / max(1, coeurs) * 100
    except (OSError, AttributeError):
        return 0.0


def servir(hote="0.0.0.0", port=PORT_DEFAUT, coeurs=0, secret=None):
    """Boucle du serveur d'un nœud (au premier plan). `coeurs` : processus de calcul (0 = tous les cœurs)."""
    import multiprocessing
    import signal
    import sys
    from concurrent.futures.process import BrokenProcessPool
    secret = os.environ.get("GYSPARK_SECRET", "") if secret is None else secret
    coeurs = int(coeurs or os.environ.get("GYSPARK_COEURS") or os.cpu_count() or 1)
    contexte = multiprocessing.get_context("spawn")
    etat = {"pool": ProcessPoolExecutor(max_workers=coeurs, mp_context=contexte)}
    verrou = threading.Lock()
    occ = {"tache": None, "n": 0}       # la tâche en cours sur ce nœud : un nœud qui travaille pour une tâche n'en reçoit pas une autre
    me = importlib.import_module("engine.gyspark")        # le même module, sous son vrai nom (la fonction est envoyée aux enfants par son nom)

    def lancer(reference, colonnes, lignes):
        for essai in (1, 2):
            try:
                return etat["pool"].submit(me._enfant, reference, colonnes, lignes).result()
            except BrokenProcessPool:
                with verrou:
                    etat["pool"] = ProcessPoolExecutor(max_workers=coeurs, mp_context=contexte)
                if essai == 2:
                    raise

    class Gestionnaire(socketserver.BaseRequestHandler):
        def handle(self):
            try:
                self.request.settimeout(300)
                req = _recevoir(self.request, secret)
            except Exception:
                return
            try:
                if req.get("op") == "ping":
                    rep = {"ok": True, "version": VERSION, "noeud": socket.gethostname(), "coeurs": coeurs, "charge": _charge(coeurs), "occupe": occ["n"] > 0}
                elif req.get("op") == "map":
                    ref = req.get("fn", "")
                    if ref not in FONCTIONS_AUTORISEES:
                        raise PermissionError(_i18n_tf("rg2.gyspark.2", v1=ref))
                    tache = req.get("tache") or uuid.uuid4().hex
                    with verrou:
                        libre = occ["n"] == 0 or occ["tache"] == tache      # les morceaux d'une MÊME tâche se partagent le nœud
                        if libre:
                            occ["tache"], occ["n"] = tache, occ["n"] + 1
                    if not libre:
                        rep = {"ok": False, "occupe": True, "erreur": "occupe", "noeud": socket.gethostname()}
                    else:
                        try:
                            rep = {"ok": True, "sortie": lancer(ref, req["colonnes"], req["lignes"]), "noeud": socket.gethostname()}
                        finally:
                            with verrou:
                                occ["n"] -= 1
                else:
                    raise ValueError(_i18n_t("rg2.gyspark.3"))
            except BaseException as exc:
                rep = {"ok": False, "erreur": f"{type(exc).__name__}: {str(exc)[:300]}", "trace": traceback.format_exc()[-1500:]}
            try:
                _envoyer(self.request, rep, secret)
            except OSError:
                pass

    class Serveur(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True
        request_queue_size = 64

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    srv = Serveur((hote, int(port)), Gestionnaire)
    try:
        srv.serve_forever()
    finally:
        srv.server_close()
        etat["pool"].shutdown(wait=False, cancel_futures=True)


# ── Client : session, DataFrame ──────────────────────────────────────────────

def _noms_colonnes(schema):
    if isinstance(schema, str):
        return [p.strip().split()[0] for p in schema.split(",") if p.strip()]
    return [str(c) for c in (schema or [])]


class _Conf:
    def __init__(self):
        self._d = {}

    def set(self, cle, valeur):
        self._d[str(cle)] = str(valeur)

    def get(self, cle, defaut=None):
        return self._d.get(str(cle), defaut)


class DataFrame:
    def __init__(self, session, colonnes, lignes, partitions=1, operation=None):
        self._s, self.columns, self._lignes, self._n, self._op = session, list(colonnes), list(lignes), max(1, int(partitions)), operation

    def repartition(self, n, *_):
        return DataFrame(self._s, self.columns, self._lignes, n, self._op)

    def mapInPandas(self, fonction, schema):
        return DataFrame(self._s, _noms_colonnes(schema), self._lignes, self._n, (fonction, self.columns))

    def _morceaux(self):
        n = min(self._n, len(self._lignes)) or 1
        base, reste = divmod(len(self._lignes), n)
        sortie, a = [], 0
        for k in range(n):
            b = a + base + (1 if k < reste else 0)
            sortie.append(self._lignes[a:b])
            a = b
        return sortie

    def collect(self):
        if self._op is None:
            return [Row(zip(self.columns, l)) for l in self._lignes]
        fonction, colonnes_entree = self._op
        ref = _reference(fonction)
        if ref not in FONCTIONS_AUTORISEES:        # fonction locale (lambda, fermeture) : elle ne peut pas voyager, elle tourne ici
            import pandas as pd
            sorties = []
            for morceau in self._morceaux():
                sorties += [df for df in fonction(iter([pd.DataFrame([list(l) for l in morceau], columns=colonnes_entree)]))]
            lignes = json.loads(pd.concat(sorties, ignore_index=True).to_json(orient="records", force_ascii=False)) if sorties else []
            return [Row(l) for l in lignes]
        return [Row(l) for l in self._s._repartir(ref, colonnes_entree, self._morceaux())]

    def count(self):
        return len(self._lignes)

    def toPandas(self):
        import pandas as pd
        return pd.DataFrame(self.collect(), columns=self.columns)


class SparkSession:
    class _Constructeur:
        def __init__(self):
            self._cible, self._conf, self._coeurs = None, {}, 0

        def remote(self, url):
            m = re.match(r"^sc://([^:/]+)(?::(\d+))?", str(url))
            if not m:
                raise ValueError(_gtf("rg5.msg.091", v1=url))
            self._cible = (m.group(1), int(m.group(2) or PORT_DEFAUT))
            return self

        def master(self, maitre):
            m = re.match(r"^local\[(\*|\d+)\]$", str(maitre))
            self._cible = ("local", 0)
            self._coeurs = int(m.group(1)) if m and m.group(1).isdigit() else 0
            return self

        def appName(self, _nom):
            return self

        def config(self, cle=None, valeur=None, **_):
            if cle is not None:
                self._conf[str(cle)] = str(valeur)
            return self

        def create(self):
            if self._cible is None:
                self._cible = ("local", 0)
            s = SparkSession(self._cible, self._coeurs)
            for k, v in self._conf.items():
                s.conf.set(k, v)
            return s

        getOrCreate = create

    class _Descripteur:
        def __get__(self, _obj, _cls):
            return SparkSession._Constructeur()

    builder = _Descripteur()

    def __init__(self, cible, coeurs=0):
        self._cible, self._coeurs = cible, coeurs
        self.conf = _Conf()
        self._fournisseur = None           # () -> [(adresse, port)] : nœuds du cluster, relus à chaud par l'application
        self._morts, self._actifs = {}, set()
        self._verrou = threading.Lock()
        self._pool_local = None
        self._version = None

    # -- extension GYSpark : la liste des nœuds est fournie (et relue) par l'application
    def definir_noeuds(self, fournisseur):
        self._fournisseur = fournisseur

    def _secret(self):
        return self.conf.get("gyspark.secret") or os.environ.get("GYSPARK_SECRET", "")

    def _executeurs(self):
        if self._cible[0] == "local":
            return [("local", 0)]
        try:
            liste = list(self._fournisseur()) if self._fournisseur else [self._cible]
        except Exception:
            liste = [self._cible]
        maintenant = time.monotonic()
        vivants = [e for e in dict.fromkeys(map(tuple, liste)) if self._morts.get(e, 0) <= maintenant]
        return vivants

    def _mort(self, executeur):
        self._morts[executeur] = time.monotonic() + MORT_S

    def _echanger(self, executeur, requete, delai):
        if executeur[0] == "local":
            return self._local(requete)
        sock = socket.create_connection(executeur, timeout=min(delai, 5))
        with self._verrou:
            self._actifs.add(sock)
        try:
            sock.settimeout(delai)
            _envoyer(sock, requete, self._secret())
            return _recevoir(sock, "")             # la réponse est signée par le serveur : on la lit sans l'exiger
        finally:
            with self._verrou:
                self._actifs.discard(sock)
            sock.close()

    def _local(self, requete):
        if requete["op"] == "ping":
            return {"ok": True, "version": VERSION, "noeud": socket.gethostname()}
        if self._pool_local is None:
            import multiprocessing
            self._pool_local = ProcessPoolExecutor(max_workers=self._coeurs or os.cpu_count() or 1, mp_context=multiprocessing.get_context("spawn"))
        try:
            return {"ok": True, "sortie": self._pool_local.submit(_enfant, requete["fn"], requete["colonnes"], requete["lignes"]).result(),
                    "noeud": socket.gethostname()}
        except Exception as exc:
            return {"ok": False, "erreur": f"{type(exc).__name__}: {str(exc)[:300]}"}

    def _capacite(self, ex):
        """Puissance libre d'un nœud : cœurs × part non occupée (ping). Nœud muet ou inconnu : 1."""
        try:
            r = self._echanger(ex, {"op": "ping"}, 3)
            if r.get("occupe"):      # déjà au travail pour une autre tâche : classé dernier, jamais choisi tant qu'un autre est libre
                return 0.0
            return max(0.05, float(r.get("coeurs") or 1) * max(0.05, 1 - float(r.get("charge") or 0) / 100))
        except Exception:
            return 1.0

    def _repartir(self, reference, colonnes, morceaux):
        """Un morceau par tâche, en parallèle, tournant sur les nœuds ; un nœud injoignable passe la main au suivant.
        Les nœuds sont classés par puissance libre : une tâche indivisible (un seul morceau) va au plus puissant, et quand il y a au plus un morceau
        par nœud, la taille de chaque morceau est proportionnelle à la puissance libre du nœud qui le reçoit."""
        executeurs = self._executeurs()
        if not executeurs:
            raise ConnectionError(_i18n_t("rg2.gyspark.4"))
        if len(executeurs) > 1:
            with ThreadPoolExecutor(max_workers=len(executeurs)) as sonde:
                cap = dict(zip(executeurs, sonde.map(self._capacite, executeurs)))
            executeurs.sort(key=lambda e: -cap[e])
            if 1 < len(morceaux) <= len(executeurs):
                lignes, poids = [l for m in morceaux for l in m], [max(cap[e], 0.05) for e in executeurs[:len(morceaux)]]
                morceaux, a = [], 0
                for k, w in enumerate(poids):
                    b = len(lignes) if k == len(poids) - 1 else min(len(lignes), max(a + 1, a + round(len(lignes) * w / sum(poids))))
                    morceaux.append(lignes[a:b])
                    a = b

        tache = uuid.uuid4().hex

        def une(k):
            requete = {"op": "map", "fn": reference, "colonnes": colonnes, "lignes": morceaux[k], "tache": tache}
            derniere, fin = None, time.monotonic() + 3600
            while time.monotonic() < fin:
                occupes = 0
                for j in range(len(executeurs)):
                    ex = executeurs[(k + j) % len(executeurs)]
                    if self._morts.get(ex, 0) > time.monotonic():
                        continue
                    try:
                        rep = self._echanger(ex, requete, 3600)
                    except (OSError, EOFError, TimeoutError) as exc:      # transport : on essaie le nœud suivant
                        derniere = exc
                        self._mort(ex)
                        continue
                    if rep.get("occupe"):      # ce nœud travaille déjà pour une autre tâche : on ne lui en confie pas une seconde, on essaie un autre
                        occupes += 1
                        continue
                    if not rep.get("ok"):
                        raise GYSparkErreur(rep.get("erreur") or _i18n_t("rg2.gyspark.5"))
                    return rep["sortie"]
                if not occupes:
                    break
                time.sleep(0.5)      # tous les nœuds libres sont pris : le morceau attend qu'un nœud se libère (il n'est pas refait sur l'initiateur)
            raise derniere or ConnectionError(_i18n_t("rg2.gyspark.4"))

        with ThreadPoolExecutor(max_workers=max(1, len(morceaux))) as pool:
            return [ligne for sortie in pool.map(une, range(len(morceaux))) for ligne in sortie]

    # -- API de session
    def createDataFrame(self, donnees, schema=None):
        lignes = [tuple(l) if not isinstance(l, dict) else tuple(l.values()) for l in donnees]
        return DataFrame(self, _noms_colonnes(schema), lignes)

    def sql(self, requete):
        """Seule la sonde `SELECT <nombre>` existe (test de joignabilité d'un serveur) : GYSpark n'est pas un moteur SQL."""
        m = re.fullmatch(r"\s*SELECT\s+(\d+)\s*;?\s*", str(requete), re.I)
        if not m:
            raise NotImplementedError(_i18n_t("rg2.gyspark.6"))
        reponse = self._echanger(self._executeurs()[0] if self._executeurs() else self._cible, {"op": "ping"}, 5)
        if not reponse.get("ok"):
            raise GYSparkErreur(reponse.get("erreur") or _i18n_t("rg2.gyspark.7"))
        self._version = reponse.get("version")
        return DataFrame(self, ["1"], [(int(m.group(1)),)])

    @property
    def version(self):
        if self._version is None:
            try:
                self._version = self._echanger(self._cible, {"op": "ping"}, 5).get("version") or VERSION
            except Exception:
                self._version = VERSION
        return self._version

    def interruptAll(self):
        with self._verrou:
            actifs = list(self._actifs)
        for sock in actifs:
            try:
                sock.shutdown(socket.SHUT_RDWR)
                sock.close()
            except OSError:
                pass
        return []

    def stop(self):
        self.interruptAll()
        if self._pool_local is not None:
            self._pool_local.shutdown(wait=False, cancel_futures=True)
            self._pool_local = None


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="python -m engine.gyspark", description=_i18n_t("rg2.gyspark.8"))
    p.add_argument("commande", choices=["serve"])
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=PORT_DEFAUT)
    p.add_argument("--cores", type=int, default=0)
    a = p.parse_args(argv)
    servir(a.host, a.port, a.cores)


if __name__ == "__main__":
    main()
