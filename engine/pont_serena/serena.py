"""Pont vers Serena en marche :  import serena

    serena.panneau._run_pg_rundb()                   # Control Panel : comme le clic sur le bouton
    serena.app.config["language"] = "fr"             # lire et écrire dans Serena
    serena.module("os").listdir("/")                 # n'importe quel module Python, dans Serena
    bouton.connect("clicked", ma_fonction)           # rappels, puis serena.attendre()

Chaque appel s'exécute DANS Serena, sur sa boucle GTK. Documentation : pont/SERENA.fr.md.
"""
import base64
import itertools
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request

FICHIER_ACCES = os.path.expanduser("~/.gykhamine_studio_pont.json")
_rappels, _numeros, _fil, _ids = {}, itertools.count(1), threading.local(), {}
_client = f"{os.getpid()}-{os.urandom(8).hex()}"
_stop = threading.Event()


def _acces():
    url, jeton = os.environ.get("SERENA_API_URL"), os.environ.get("SERENA_API_TOKEN")
    if url and jeton is not None:
        return url, jeton
    try:                                    # script lancé hors de Serena, sur le même poste
        with open(FICHIER_ACCES, encoding="utf-8") as f:
            d = json.load(f)
        return d["url"], d["jeton"]
    except (OSError, ValueError, KeyError):
        raise RuntimeError("Serena n'est pas lancé : le pont n'est pas ouvert") from None


def _poster(demande):
    url, jeton = _acces()
    demande = {**demande, "client": _client, "pid": os.getpid()}
    requete = urllib.request.Request(url + "/pont", json.dumps(demande).encode(),
                                     {"X-GY-Plugin-Token": jeton, "Content-Type": "application/json"})
    gestionnaires = [urllib.request.ProxyHandler({})]
    if url.startswith("https:"):            # API réseau : SERENA_API_CA = certificat de Serena
        gestionnaires.append(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=os.environ.get("SERENA_API_CA"))))
    try:
        with urllib.request.build_opener(*gestionnaires).open(requete) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(json.load(e).get("error", str(e))) from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"Serena injoignable : {e.reason}") from None


def _repondre(reponse):
    """Exécute les rappels demandés par Serena jusqu'au résultat."""
    while "rappel" in reponse:
        d = reponse["rappel"]
        pile = _fil.__dict__.setdefault("pile", [])
        pile.append(d["n"])                 # les appels faits pendant le rappel reviennent au même fil de Serena
        try:
            suite = {"valeur": _encoder(_rappels[d["id"]](*_decoder(d["args"])))}
        except BaseException as exc:
            suite = {"erreur": f"{type(exc).__name__} : {exc}"}
        finally:
            pile.pop()
        reponse = _poster({"action": "reponse", "n": d["n"], **suite})
    return _decoder(reponse.get("data"))


def _envoyer(demande):
    pile = getattr(_fil, "pile", None)
    return _repondre(_poster({**demande, "pendant": pile[-1]} if pile else demande))


def _encoder(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, Pont):
        return {"$": "p", "racine": v._racine, "ref": v._ref, "chemin": v._chemin}
    if isinstance(v, list):
        return [_encoder(x) for x in v]
    if isinstance(v, (tuple, set, frozenset)):
        return {"$": "t" if isinstance(v, tuple) else "s" if isinstance(v, set) else "f", "v": [_encoder(x) for x in v]}
    if isinstance(v, dict):
        return {"$": "d", "v": [[_encoder(k), _encoder(x)] for k, x in v.items()]}
    if isinstance(v, (bytes, bytearray)):
        return {"$": "b" if isinstance(v, bytes) else "a", "v": base64.b64encode(v).decode()}
    if isinstance(v, os.PathLike):
        return {"$": "c", "v": os.fspath(v)}
    if callable(v):
        if v not in _ids:
            _ids[v] = next(_numeros)
            _rappels[_ids[v]] = v
        return {"$": "r", "id": _ids[v]}
    raise TypeError(f"Argument non transmissible : {type(v).__name__}")


_TYPES = {"t": tuple, "s": set, "f": frozenset}


def _decoder(v):
    if isinstance(v, list):
        return [_decoder(x) for x in v]
    if not isinstance(v, dict):
        return v
    t = v["$"]
    if t == "o":
        return Pont(None, (), v["ref"], v["type"])
    if t == "d":
        return {_decoder(k): _decoder(x) for k, x in v["v"]}
    if t in _TYPES:
        return _TYPES[t](_decoder(x) for x in v["v"])
    octets = base64.b64decode(v["v"])
    return octets if t == "b" else bytearray(octets)


# Noms que Python cherche tout seul sur un objet (copie, numpy, inspect) : passer par serena.attr pour les atteindre.
_SONDES = {"__deepcopy__", "__array__", "__array_interface__", "__array_struct__", "__wrapped__"}


class Pont:
    def __init__(self, racine, chemin=(), ref=None, type_=""):
        self.__dict__.update(_racine=racine, _chemin=tuple(chemin), _ref=ref, _type=type_)

    def __getattr__(self, nom):
        if nom in _SONDES:
            raise AttributeError(nom)
        return attr(self, nom)

    def __setattr__(self, nom, valeur):
        self._demande("ecrire", nom=nom, valeur=_encoder(valeur))

    def __delattr__(self, nom):
        self._demande("effacer", nom=nom)

    def _demande(self, action, **plus):
        return _envoyer({"action": action, "racine": self._racine, "ref": self._ref, "chemin": self._chemin, **plus})

    def _operation(self, nom, *args):
        return self._demande("operation", nom=nom, args=_encoder(list(args)))

    def __call__(self, *args, **kwargs):
        return self._demande("appeler", args=_encoder(list(args)), kwargs=_encoder(kwargs))

    def lire(self):
        return self._demande("lire")

    def liste(self):
        return self._demande("liste")

    def __getitem__(self, cle):
        return self._operation("getitem", cle)

    def __setitem__(self, cle, valeur):
        self._operation("setitem", cle, valeur)

    def __delitem__(self, cle):
        self._operation("delitem", cle)

    def __contains__(self, valeur):
        return self._operation("contains", valeur)

    def __len__(self):
        return self._operation("len")

    def __bool__(self):
        return self._operation("truth")

    def __iter__(self):
        return iter(self._operation("iter"))

    def __str__(self):
        return self._operation("str")

    def __fspath__(self):
        return self._operation("fspath")

    def __enter__(self):
        return self.__getattr__("__enter__")()

    def __exit__(self, *erreur):
        return self.__getattr__("__exit__")(None, None, None)

    def __repr__(self):
        return f"<pont {self._type or self._racine or self._ref} {'.'.join(self._chemin)}>"


def attr(objet, nom):
    """N'importe quel attribut, y compris lire, liste, _ref ou __class__."""
    return Pont(objet._racine, (*objet._chemin, nom), objet._ref, objet._type)


def module(nom):
    """N'importe quel module Python chargé dans Serena ; « .app » désigne le sous-paquet app de Serena."""
    return Pont("import:" + nom)


def en_fond(objet, *args, **kwargs):
    """Appel hors de la boucle GTK : la fenêtre de Serena reste utilisable (pas pour les widgets)."""
    return objet._demande("appeler", args=_encoder(list(args)), kwargs=_encoder(kwargs), fond=True)


def attendre(duree=None):
    """Sert les rappels (signaux GTK, événements) jusqu'à serena.arreter() ou la fin de la durée en secondes."""
    fin = None if duree is None else time.monotonic() + duree
    _stop.clear()
    while not _stop.is_set():
        reste = 1.0 if fin is None else min(1.0, fin - time.monotonic())
        if reste <= 0:
            break
        _repondre(_poster({"action": "attendre", "delai": reste}))


def arreter():
    _stop.set()


def oublier():
    """Libère les objets que Serena garde pour les ponts."""
    _envoyer({"action": "oublier"})


app = Pont("app")
panneau = Pont("panneau")        # Control Panel
fichiers = Pont("fichiers")      # gestionnaire de fichiers


def __getattr__(nom):            # serena.<module> : un module de Serena
    if nom.startswith("__"):
        raise AttributeError(nom)
    return Pont("module:" + nom)
